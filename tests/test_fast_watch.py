"""Fast lane: board discovery, first-read baseline, screens, hand-offs, failure alerts."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app import fast_watch, outreach
from app.alerts import AlertConfig
from app.fast_watch import Board, FastConfig, FastWatcher

NOW = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)
GH = Board("greenhouse", "acme", "Acme")
ASH = Board("ashby", "zeta", "Zeta AI")


class Resp:
    def __init__(self, payload=None, status=200, headers=None):
        self.payload = payload
        self.status_code = status
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class FakeSession:
    """Answers by URL prefix; records every call."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def _answer(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        for prefix, answer in self.routes.items():
            if url.startswith(prefix):
                answer = answer(method, url, kwargs) if callable(answer) else answer
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected {method} {url}")

    def get(self, url, **kwargs):
        return self._answer("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self._answer("POST", url, **kwargs)


def gh_list(*jobs):
    return Resp({"jobs": [
        {"id": jid, "title": title, "location": {"name": loc}, "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{jid}",
         "first_published": (NOW - timedelta(minutes=20)).isoformat()}
        for jid, title, loc in jobs
    ]})


def gh_detail(text):
    return Resp({"content": "&lt;p&gt;" + text + "&lt;/p&gt;"})


def config(tmp_path, **values):
    base = {
        "JOB_ALERTS_CHANNEL": "ntfy", "NTFY_TOPIC": "t",
        "FAST_WATCH_STATE": str(tmp_path / "fast.json"),
        "FAST_WATCH_EVENTS": str(tmp_path / "events.jsonl"),
    }
    base.update(values)
    return FastConfig(AlertConfig(base))


class Sent:
    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    def __call__(self, title, text, jobs):
        if self.fail:
            raise RuntimeError("down")
        self.messages.append((title, text, jobs))


def watcher(tmp_path, session, sent=None, boards=(GH,), **values):
    return FastWatcher(config(tmp_path, **values), boards=list(boards), sender=sent or Sent(),
                       session=session, now=lambda: NOW)


# --------------------------------------------------------------------- discovery
def test_discover_boards_reads_scraper_calls_and_company_names(tmp_path):
    (tmp_path / "acme.py").write_text('return fetch_greenhouse_jobs("acmeinc", roles, days)\n')
    (tmp_path / "zeta.py").write_text("return fetch_ashby_jobs('zeta', roles, days)\n")
    (tmp_path / "wd.py").write_text("return fetch_workday_jobs('x', roles)\n")
    (tmp_path / "ats_boards.py").write_text('fetch_greenhouse_jobs("ignored", r)\n')
    boards = fast_watch.discover_boards(tmp_path, company_names={"acme": "Acme Corp"})
    assert {(b.ats, b.board, b.company) for b in boards} == {
        ("greenhouse", "acmeinc", "Acme Corp"), ("ashby", "zeta", "Zeta")}


def test_real_repo_has_public_boards_and_company_names():
    boards = fast_watch.discover_boards()
    assert len(boards) > 100
    assert fast_watch.load_company_names()  # parsed without importing the scheduler


def test_extra_boards_parse():
    boards = fast_watch.parse_extra_boards("greenhouse:foo:Foo Inc, lever:bar, workday:nope, junk")
    assert [(b.ats, b.board, b.company) for b in boards] == [("greenhouse", "foo", "Foo Inc"), ("lever", "bar", "Bar")]


# --------------------------------------------------------------------- baseline and new jobs
def test_first_read_is_baseline_then_only_new_jobs_alert(tmp_path):
    routes = {"https://boards-api.greenhouse.io/v1/boards/acme/jobs/": gh_detail("We sponsor visas."),
              "https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list((1, "Data Scientist", "Austin, TX"))}
    session = FakeSession(routes)
    sent = Sent()
    summary = watcher(tmp_path, session, sent).run_once()
    assert summary["baselined"] == 1 and sent.messages == []

    routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = gh_list(
        (1, "Data Scientist", "Austin, TX"), (2, "Machine Learning Engineer", "Remote - US"),
        (3, "Account Executive", "Austin, TX"), (4, "ML Engineer", "London, UK"))
    summary = watcher(tmp_path, session, sent).run_once()
    assert summary["new"] == 3
    assert [m[0] for m in sent.messages] == ["New job: Machine Learning Engineer at Acme"]
    title, text, jobs = sent.messages[0]
    assert "Sponsorship: posting offers it" in text
    assert "Note to recruiter" in text
    assert jobs[0]["ntfy_tags"].startswith("fastjob")
    assert "view, Apply, https://boards.greenhouse.io/acme/jobs/2" in jobs[0]["ntfy_actions"]

    # Third pass with nothing new: no repeat.
    watcher(tmp_path, session, sent).run_once()
    assert len(sent.messages) == 1
    assert "Acme|2" in fast_watch.handled_keys(tmp_path / "fast.json")


def test_old_postings_are_not_alerted(tmp_path):
    session = FakeSession({"https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list()})
    w = watcher(tmp_path, session)
    w.run_once()
    old = {"id": 9, "title": "Data Scientist", "location": {"name": "Ohio"}, "absolute_url": "https://x/9",
           "first_published": (NOW - timedelta(days=5)).isoformat()}
    session.routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = Resp({"jobs": [old]})
    sent = Sent()
    assert watcher(tmp_path, session, sent).run_once()["new"] == 1
    assert sent.messages == []


# --------------------------------------------------------------------- sponsorship screen and sheet queue
def _two_pass(tmp_path, routes, sent, **values):
    session = FakeSession(routes)
    first = dict(routes)
    session.routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = gh_list()
    watcher(tmp_path, session, sent, **values).run_once()
    session.routes = first
    return session, watcher(tmp_path, session, sent, **values).run_once()


def test_no_sponsorship_posting_alerts_as_skip_and_is_not_queued(tmp_path):
    routes = {
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/": gh_detail(
            "Candidates must be authorized to work. We are unable to sponsor visas for this role."),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list((5, "AI Engineer", "Columbus, OH")),
        "https://script.google.com": AssertionError("must not queue"),
    }
    sent = Sent()
    session, summary = _two_pass(tmp_path, routes, sent, SHEET_CONNECTOR_URL="https://script.google.com/macros/s/x/exec",
                                 SHEET_CONNECTOR_KEY="k")
    assert summary["skipped_no_sponsor"] == 1 and summary["queued"] == 0
    title, text, jobs = sent.messages[0]
    assert title.startswith("Skip (no sponsorship)")
    assert "unable to sponsor" in text and "Note to recruiter" not in text
    assert jobs[0]["ntfy_tags"] == "warning"


def test_queue_follows_apps_script_redirect_with_key_in_body(tmp_path):
    def post(method, url, kwargs):
        body = json.loads(kwargs["data"])
        assert body["key"] == "secret" and body["action"] == "queue"
        assert body["notes"].startswith("FAST ") and "Acme - Data Scientist" in body["notes"]
        assert kwargs["allow_redirects"] is False
        return Resp(status=302, headers={"Location": "https://script.googleusercontent.com/echo?x=1"})

    routes = {
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/": gh_detail("Great team."),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list((7, "Data Scientist (R12345)", "Ohio")),
        "https://script.google.com": post,
        "https://script.googleusercontent.com": Resp({"ok": True, "status": "added", "row": 2}),
    }
    sent = Sent()
    session, summary = _two_pass(tmp_path, routes, sent, SHEET_CONNECTOR_URL="https://script.google.com/macros/s/x/exec",
                                 SHEET_CONNECTOR_KEY="secret")
    assert summary["queued"] == 1
    assert "Queue: added to New Jobs row 2" in sent.messages[0][1]
    assert sent.messages[0][2][0]["ntfy_tags"] == "fastjob,queued"
    assert "secret" not in "".join(call[1] for call in session.calls)  # key never in a URL


def test_sheet_failure_sends_a_problem_alert_but_still_alerts_the_job(tmp_path):
    routes = {
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/": gh_detail(""),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list((8, "Data Scientist", "Ohio")),
        "https://script.google.com": Resp({"ok": False, "error": "bad key"}),
    }
    sent = Sent()
    _, summary = _two_pass(tmp_path, routes, sent, SHEET_CONNECTOR_URL="https://script.google.com/x", SHEET_CONNECTOR_KEY="k")
    titles = [m[0] for m in sent.messages]
    assert titles == ["New job: Data Scientist at Acme", "Job watcher problem"]
    assert "bad key" in sent.messages[1][1]
    assert "sheet push failed" in sent.messages[0][1]


def test_failed_alert_is_retried_next_pass(tmp_path):
    routes = {
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/": gh_detail(""),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list((11, "Data Scientist", "Ohio")),
    }
    _two_pass(tmp_path, routes, Sent(fail=True))
    assert "Acme|11" not in fast_watch.handled_keys(tmp_path / "fast.json")


# --------------------------------------------------------------------- board failures
def test_board_failure_alerts_once_after_threshold(tmp_path):
    session = FakeSession({"https://boards-api.greenhouse.io": ConnectionError("boom")})
    sent = Sent()
    for _ in range(4):
        watcher(tmp_path, session, sent, FAST_WATCH_FAIL_ALERT_AFTER="3").run_once()
    problems = [m for m in sent.messages if m[0] == "Job watcher problem"]
    assert len(problems) == 1 and "failed 3 checks in a row" in problems[0][1]


def test_one_board_failing_does_not_stop_others(tmp_path):
    session = FakeSession({
        "https://boards-api.greenhouse.io": ConnectionError("boom"),
        "https://api.ashbyhq.com/posting-api/job-board/zeta": Resp({"jobs": []}),
    })
    summary = watcher(tmp_path, session, boards=(GH, ASH)).run_once()
    assert summary["failed"] == 1 and summary["baselined"] == 1


# --------------------------------------------------------------------- parsers
def test_ashby_and_lever_lists_carry_descriptions():
    session = FakeSession({
        "https://api.ashbyhq.com": Resp({"jobs": [
            {"id": "a1", "title": "LLM Engineer", "location": "NYC", "jobUrl": "https://jobs.ashbyhq.com/zeta/a1",
             "publishedAt": "2026-12-11T19:00:00Z", "descriptionPlain": "No visa sponsorship.", "isListed": True},
            {"id": "a2", "title": "Hidden", "isListed": False}]}),
        "https://api.lever.co": Resp([
            {"id": "l1", "text": "Data Scientist", "categories": {"location": "Columbus, OH"},
             "hostedUrl": "https://jobs.lever.co/x/l1", "createdAt": 1765483200000, "descriptionPlain": "Hi"}]),
    })
    ash = fast_watch.fetch_board(ASH, session)
    assert [j["job_id"] for j in ash] == ["a1"] and ash[0]["description"] == "No visa sponsorship."
    lever = fast_watch.fetch_board(Board("lever", "x", "X"), session)
    assert lever[0]["location"] == "Columbus, OH" and lever[0]["posted"].year == 2025


def test_smartrecruiters_pages_and_builds_urls():
    pages = [
        Resp({"totalFound": 2, "content": [{"id": "s1", "name": "Data Scientist", "location": {"city": "Columbus", "region": "OH", "country": "us"}}]}),
        Resp({"totalFound": 2, "content": [{"id": "s2", "name": "ML Engineer", "location": {"fullLocation": "Remote"}}]}),
    ]
    session = FakeSession({"https://api.smartrecruiters.com": lambda m, u, k: pages.pop(0)})
    jobs = fast_watch.fetch_board(Board("smartrecruiters", "Acme1", "Acme"), session)
    assert [j["job_url"] for j in jobs] == ["https://jobs.smartrecruiters.com/Acme1/s1", "https://jobs.smartrecruiters.com/Acme1/s2"]
    assert jobs[0]["location"] == "Columbus, OH, us"


# --------------------------------------------------------------------- schedule window
@pytest.mark.parametrize("utc_hour,expected", [(11, False), (12, True), (23, True), (3, True), (4, False)])
def test_hours_window_in_eastern_time(tmp_path, utc_hour, expected):
    cfg = config(tmp_path, FAST_WATCH_HOURS="7-22")
    # 2026-12-11 is a Friday; ET = UTC-5 in December. 03:00 UTC Sat = 22:00 ET Fri.
    assert cfg.in_window(datetime(2026, 12, 11, utc_hour, 0, tzinfo=timezone.utc) if utc_hour >= 5
                         else datetime(2026, 12, 12, utc_hour, 0, tzinfo=timezone.utc)) is expected


def test_weekday_only_window(tmp_path):
    cfg = config(tmp_path, FAST_WATCH_DAYS="mon-fri", FAST_WATCH_HOURS="0-23")
    assert cfg.in_window(datetime(2026, 12, 11, 15, tzinfo=timezone.utc))  # Friday
    assert not cfg.in_window(datetime(2026, 12, 12, 15, tzinfo=timezone.utc))  # Saturday


def test_dry_run_saves_nothing(tmp_path):
    session = FakeSession({"https://boards-api.greenhouse.io": gh_list()})
    w = FastWatcher(config(tmp_path), boards=[GH], session=session, now=lambda: NOW, dry_run=True)
    w.run_once()
    assert not (tmp_path / "fast.json").exists()


# --------------------------------------------------------------------- alerts.py shares the ledger
def test_regular_alerts_skip_jobs_the_fast_lane_sent(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.alerts import send_new_job_alerts
    from app.db.models import Base, Job

    fast_watch.save_state(tmp_path / "fast.json", {"boards": {}, "handled": {"Acme|42": NOW.isoformat()}})
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    seen = datetime(2026, 12, 11, 19, 30)
    for jid in ("42", "43"):
        db.add(Job(job_id=jid, job_title="Data Scientist", location="Ohio", job_url=f"https://x/{jid}",
                   company="Acme", date_posted=datetime(2026, 12, 11), first_seen=seen, is_active=True))
    db.commit()
    cfg = AlertConfig({"JOB_ALERTS_CHANNEL": "ntfy", "NTFY_TOPIC": "t", "JOB_ALERTS_STATE": str(tmp_path / "a.json"),
                       "FAST_WATCH_STATE": str(tmp_path / "fast.json")})
    sent = Sent()
    count = send_new_job_alerts(db=db, config=cfg, sender=sent, now=datetime(2026, 12, 11, 20, 0),
                                first_run_since=datetime(2026, 12, 11, 19, 0))
    assert count == 1 and sent.messages[0][2][0]["job_id"] == "43"


# --------------------------------------------------------------------- outreach
def test_outreach_notes_fit_limit_and_keep_name_placeholder():
    notes = outreach.draft_notes("A Very Long Company Name Incorporated",
                                 "Senior Machine Learning Engineer, Recommendations and Personalization - R123456",
                                 name="Sam", pitch="data scientist who ships ML and LLM products", limit=290)
    for note in notes.values():
        assert len(note.replace("{first}", "x" * 10)) <= 290
        assert note.startswith("Hi {first},")
        assert not any(ch.isdigit() for ch in note)


def test_short_title_drops_req_numbers():
    assert outreach.short_title("Data Scientist II (R0012345)") == "Data Scientist II"
    assert outreach.short_title("ML Engineer - Remote | Team X") == "ML Engineer"


def test_people_search_links_are_linkedin_searches_only():
    urls = outreach.people_search_urls("Acme", "Machine Learning Engineer")
    assert all(u.startswith("https://www.linkedin.com/search/results/people/?") for u in urls.values())
    assert "machine+learning+manager" in urls["hiring_manager"]


def test_clay_handoff_posts_job_and_reports_failure():
    calls = []

    class S:
        @staticmethod
        def post(url, json=None, headers=None, timeout=None):
            calls.append((url, json, headers))
            return Resp({}, status=500)

    import app.outreach as mod
    original = mod.requests
    mod.requests = S
    try:
        ok = outreach.send_to_clay({"company": "Acme", "job_title": "Data Scientist", "job_url": "u"},
                                   "https://api.clay.com/hook", token="t")
    finally:
        mod.requests = original
    assert ok is False
    assert calls[0][2] == {"x-clay-webhook-auth": "t"} and calls[0][1]["company"] == "Acme"
