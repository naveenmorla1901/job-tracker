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
    # the alert channel is back: the job goes out on the next pass
    routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = gh_list((11, "Data Scientist", "Ohio"))
    sent = Sent()
    watcher(tmp_path, FakeSession(routes), sent).run_once()
    assert [m[0] for m in sent.messages] == ["New job: Data Scientist at Acme"]
    assert "Acme|11" in fast_watch.handled_keys(tmp_path / "fast.json")


def test_failed_alert_gives_up_after_three_tries(tmp_path):
    routes = {
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/": gh_detail(""),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": gh_list((11, "Data Scientist", "Ohio")),
    }
    _two_pass(tmp_path, routes, Sent(fail=True))
    routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = gh_list((11, "Data Scientist", "Ohio"))
    down = Sent(fail=True)
    for _ in range(3):
        watcher(tmp_path, FakeSession(routes), down).run_once()
    sent = Sent()
    watcher(tmp_path, FakeSession(routes), sent).run_once()
    assert sent.messages == []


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


# --------------------------------------------------------------------- reposts, outreach tab, email draft
GH_LIST = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
GH_DETAIL = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/"
SHEET = "https://script.google.com/macros/s/x/exec"


def sheet_route(log):
    def answer(method, url, kwargs):
        body = json.loads(kwargs["data"])
        log.append(body)
        if body["action"] == "queue":
            return Resp({"ok": True, "status": "added", "row": 2})
        return Resp({"ok": True, "status": "added"})
    return answer


def test_repost_under_new_id_is_not_alerted_or_queued(tmp_path):
    routes = {GH_DETAIL: gh_detail("We sponsor visas."),
              GH_LIST: gh_list((1, "Data Scientist (R-12345)", "Austin, TX"))}
    session = FakeSession(routes)
    sent = Sent()
    watcher(tmp_path, session, sent).run_once()
    # Same role posted again with a new id and req number; a different city is a new job.
    routes[GH_LIST] = gh_list((5, "Data Scientist - R-99881", "Austin, TX"),
                              (6, "Data Scientist (R-12345)", "Remote - US"))
    summary = watcher(tmp_path, session, sent).run_once()
    assert summary["reposts"] == 1
    assert [m[2][0]["job_url"] for m in sent.messages] == ["https://boards.greenhouse.io/acme/jobs/6"]
    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert any(e.get("kind") == "repost" and e["job_id"] == "5" for e in events)


def test_repost_key_ignores_req_numbers_and_case():
    a = fast_watch.repost_key({"job_title": "Senior Data Scientist (R-12345)", "location": "Austin, TX"})
    b = fast_watch.repost_key({"job_title": "senior data scientist - R99881", "location": "austin tx"})
    assert a == b


def test_queued_job_writes_outreach_row_and_passes_company_title(tmp_path):
    routes = {GH_DETAIL: gh_detail("Visa sponsorship available."),
              GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    log = []
    routes[SHEET] = sheet_route(log)
    session = FakeSession(routes)
    sent = Sent()
    values = {"SHEET_CONNECTOR_URL": SHEET, "SHEET_CONNECTOR_KEY": "k", "OUTREACH_NAME": "Sam"}
    watcher(tmp_path, session, sent, **values).run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (2, "Applied Scientist, LLM", "Remote - US"))
    summary = watcher(tmp_path, session, sent, **values).run_once()
    assert summary["queued"] == 1 and summary["outreach_logged"] == 1
    queue, row = log
    assert queue["action"] == "queue" and queue["company"] == "Acme" and queue["title"] == "Applied Scientist, LLM"
    assert row["action"] == "outreach" and row["key"] == "k"
    assert row["url"] == "https://boards.greenhouse.io/acme/jobs/2"
    assert row["note_recruiter"].startswith("Hi {first},")
    assert row["email_subject"] == "Applied Scientist, LLM application at Acme"
    assert row["email_body"].rstrip().endswith("Sam")
    assert "linkedin.com/search/results/people" in row["recruiter_search"]


def test_outreach_row_failure_does_not_block_alert(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}

    def answer(method, url, kwargs):
        body = json.loads(kwargs["data"])
        if body["action"] == "outreach":
            return Resp({"ok": False, "error": "unknown action"})
        return Resp({"ok": True, "status": "added"})
    routes[SHEET] = answer
    session = FakeSession(routes)
    sent = Sent()
    values = {"SHEET_CONNECTOR_URL": SHEET, "SHEET_CONNECTOR_KEY": "k"}
    watcher(tmp_path, session, sent, **values).run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (2, "ML Engineer", "Remote - US"))
    summary = watcher(tmp_path, session, sent, **values).run_once()
    assert summary["alerted"] == 1 and summary["outreach_logged"] == 0
    assert summary["problems"] == []


def test_already_applied_similar_role_is_reported_and_not_sent_to_clay(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    clay = []
    routes[SHEET] = lambda m, u, k: Resp({"ok": True, "status": "logged-similar", "date": "2026-11-30"})
    routes["https://api.clay.com/"] = lambda m, u, k: clay.append(k) or Resp({})
    session = FakeSession(routes)
    sent = Sent()
    values = {"SHEET_CONNECTOR_URL": SHEET, "SHEET_CONNECTOR_KEY": "k",
              "CLAY_WEBHOOK_URL": "https://api.clay.com/v3/sources/webhook/x"}
    watcher(tmp_path, session, sent, **values).run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (2, "ML Engineer", "Remote - US"))
    watcher(tmp_path, session, sent, **values).run_once()
    assert "same role at Acme already in Applied Jobs (2026-11-30)" in sent.messages[0][1]
    assert clay == []
    assert sent.messages[0][2][0]["ntfy_tags"] == "fastjob,notqueued"


def test_email_draft_has_placeholder_and_no_digits():
    email = outreach.draft_email("Acme", "Senior Data Scientist (R-12345)", name="Sam", pitch="data scientist who ships ML")
    assert email["subject"] == "Senior Data Scientist application at Acme"
    assert email["body"].startswith("Hi {first},")
    assert not any(ch.isdigit() for ch in email["body"])


def test_daily_summary_once_on_first_pass_of_new_day(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    session = FakeSession(routes)
    sent = Sent()
    day1 = NOW  # 15:00 New York
    FastWatcher(config(tmp_path), boards=[GH], sender=sent, session=session, now=lambda: day1).run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (2, "ML Engineer", "Remote - US"))
    FastWatcher(config(tmp_path), boards=[GH], sender=sent, session=session, now=lambda: day1).run_once()
    assert [m[0] for m in sent.messages] == ["New job: ML Engineer at Acme"]
    day2 = NOW + timedelta(hours=17)  # 08:00 New York next day
    for _ in range(2):
        FastWatcher(config(tmp_path), boards=[GH], sender=sent, session=session, now=lambda: day2).run_once()
    summaries = [m for m in sent.messages if m[0].startswith("Job watcher, ")]
    assert len(summaries) == 1
    title, text, jobs = summaries[0]
    assert title == "Job watcher, 2026-12-11"
    assert "2 checks of 1 boards. 1 jobs alerted" in text and "All boards answering." in text
    assert jobs[0]["ntfy_tags"] == "fastwatch"


def test_daily_summary_can_be_turned_off(tmp_path):
    routes = {GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    session = FakeSession(routes)
    sent = Sent()
    FastWatcher(config(tmp_path, FAST_WATCH_DAILY_SUMMARY="false"), boards=[GH], sender=sent, session=session,
                now=lambda: NOW).run_once()
    FastWatcher(config(tmp_path, FAST_WATCH_DAILY_SUMMARY="false"), boards=[GH], sender=sent, session=session,
                now=lambda: NOW + timedelta(days=1)).run_once()
    assert sent.messages == []


# --------------------------------------------------------------------- Workday lane (off unless chosen)
WD = Board("workday", "acme.wd5.myworkdayjobs.com/acme/Careers", "Acme", "acme")
WD_JOBS = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"
WD_DETAIL = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/"


def wd_list(*jobs):
    def answer(method, url, kwargs):
        assert method == "POST" and kwargs["json"]["limit"] == fast_watch.WORKDAY_PAGE
        return Resp({"total": len(jobs), "jobPostings": [
            {"title": title, "externalPath": f"/job/Austin-TX/{title.replace(' ', '-')}_{rid}",
             "locationsText": loc, "postedOn": posted, "bulletFields": [loc]}
            for rid, title, loc, posted in jobs]})
    return answer


def test_workday_discovery_and_selection(tmp_path):
    (tmp_path / "acme.py").write_text(
        'url = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"\n')
    (tmp_path / "beta.py").write_text("u='https://beta.wd1.myworkdayjobs.com/wday/cxs/betainc/Ext/jobs'\n")
    boards = fast_watch.discover_workday_boards(tmp_path, company_names={"beta": "Beta Inc"})
    assert {b.key for b in boards} == {"workday:acme.wd5.myworkdayjobs.com/acme/Careers",
                                       "workday:beta.wd1.myworkdayjobs.com/betainc/Ext"}
    assert fast_watch.select_workday_boards(boards, []) == []
    assert [b.scraper for b in fast_watch.select_workday_boards(boards, ["betainc"])] == ["beta"]
    assert [b.scraper for b in fast_watch.select_workday_boards(boards, ["Beta Inc"])] == ["beta"]
    assert len(fast_watch.select_workday_boards(boards, ["all"])) == 2


def test_real_repo_workday_sites_found():
    assert len(fast_watch.discover_workday_boards()) > 100


def test_workday_ids_come_from_the_path_not_bullet_fields():
    session = FakeSession({WD_JOBS: wd_list(("R1", "Data Scientist", "Remote", "Posted Today"),
                                            ("R2", "ML Engineer", "Remote", "Posted Today"))})
    jobs = fast_watch.fetch_board(WD, session, ["data"], NOW)
    assert sorted(j["job_id"] for j in jobs) == ["R1", "R2"]


def test_posted_on_parsing():
    assert fast_watch.parse_posted_on("Posted Today", NOW) == NOW
    assert fast_watch.parse_posted_on("Posted Yesterday", NOW) == NOW - timedelta(days=1)
    assert fast_watch.parse_posted_on("Posted 3 Days Ago", NOW) == NOW - timedelta(days=3)
    assert fast_watch.parse_posted_on("Posted 30+ Days Ago", NOW) == NOW - timedelta(days=31)
    assert fast_watch.parse_posted_on("", NOW) is None


def test_workday_reads_every_nth_pass_and_alerts_new_posting(tmp_path):
    routes = {WD_JOBS: wd_list(("R100", "Data Scientist", "Austin, TX", "Posted 5 Days Ago")),
              WD_DETAIL: Resp({"jobPostingInfo": {"jobDescription": "<p>Sponsorship available.</p>"}})}
    session = FakeSession(routes)
    sent = Sent()
    values = {"FAST_WATCH_WORKDAY_EVERY_PASSES": "2"}
    w = lambda: watcher(tmp_path, session, sent, boards=(WD,), **values)
    assert w().run_once()["baselined"] == 1          # pass 0: read, baseline
    posts = sum(1 for c in session.calls if c[0] == "POST")
    assert posts == 2                                 # one search per term
    routes[WD_JOBS] = wd_list(("R100", "Data Scientist", "Austin, TX", "Posted 5 Days Ago"),
                              ("R200", "Machine Learning Engineer", "Remote, USA", "Posted Today"))
    assert w().run_once()["read"] == 0                # pass 1: Workday not due
    summary = w().run_once()                          # pass 2: due again
    assert summary["read"] == 1 and summary["alerted"] == 1
    title, text, jobs = sent.messages[0]
    assert title == "New job: Machine Learning Engineer at Acme"
    assert jobs[0]["job_url"] == "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Austin-TX/Machine-Learning-Engineer_R200"
    assert "posting offers it" in text
    assert "Acme|R200" in fast_watch.handled_keys(tmp_path / "fast.json")


def test_board_pauses_after_429(tmp_path):
    routes = {GH_LIST: Resp({}, status=429)}
    session = FakeSession(routes)
    w = watcher(tmp_path, session, Sent())
    w.run_once()
    state = fast_watch.load_state(tmp_path / "fast.json")
    assert state["boards"]["greenhouse:acme"]["paused_until"] > NOW.isoformat()
    calls = len(session.calls)
    assert w.run_once()["read"] == 0 and len(session.calls) == calls
    later = FastWatcher(config(tmp_path), boards=[GH], sender=Sent(), session=session,
                        now=lambda: NOW + timedelta(hours=3))
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"))
    later.run_once()
    assert "paused_until" not in fast_watch.load_state(tmp_path / "fast.json")["boards"]["greenhouse:acme"]


def test_check_setup_pings_connector_and_flags_gaps(tmp_path):
    session = FakeSession({SHEET: lambda m, u, k: Resp({"ok": True, "queued": 4})
                           if json.loads(k["data"])["action"] == "ping" else Resp({"ok": False})})
    cfg = config(tmp_path, SHEET_CONNECTOR_URL=SHEET, SHEET_CONNECTOR_KEY="k")
    w = FastWatcher(cfg, boards=[GH, WD], sender=Sent(), session=session, now=lambda: NOW)
    lines = fast_watch.check_setup(cfg, w, session)
    text = "\n".join(lines)
    assert "1 greenhouse, 1 workday" in text
    assert "sheet connector answers; 4 links in New Jobs" in text
    assert "OUTREACH_NAME" in text and not any(l.startswith("PROBLEM") for l in lines)

    # No channel but a sheet is sheet-only mode, not a problem; the bad key still is.
    bad = config(tmp_path, JOB_ALERTS_CHANNEL="", SHEET_CONNECTOR_URL=SHEET, SHEET_CONNECTOR_KEY="wrong")
    session = FakeSession({SHEET: Resp({"ok": False, "error": "bad key"})})
    lines = fast_watch.check_setup(bad, FastWatcher(bad, boards=[GH], sender=Sent(), session=session), session)
    assert [l for l in lines if l.startswith("PROBLEM")] == ["PROBLEM sheet connector: sheet connector refused: bad key"]
    assert any(l.startswith("OK      sheet-only mode") for l in lines)

    # Neither a channel nor a sheet: nothing would ever go out.
    empty = config(tmp_path, JOB_ALERTS_CHANNEL="")
    lines = fast_watch.check_setup(empty, FastWatcher(empty, boards=[GH], session=session), session)
    assert any(l.startswith("PROBLEM nothing to send to") for l in lines)


# --------------------------------------------------------------------- priority
def test_priority_adds_sponsorship_and_freshness():
    from app.job_signals import SPONSORSHIP_INCLUDED, SPONSORSHIP_NOT_MENTIONED
    assert fast_watch.priority(70, SPONSORSHIP_INCLUDED, NOW - timedelta(minutes=30), NOW) == 90
    assert fast_watch.priority(70, SPONSORSHIP_NOT_MENTIONED, NOW - timedelta(hours=5), NOW) == 75
    assert fast_watch.priority(70, SPONSORSHIP_NOT_MENTIONED, NOW - timedelta(days=2), NOW) == 70
    assert fast_watch.priority(70, SPONSORSHIP_NOT_MENTIONED, None, NOW) == 70


def test_best_match_of_a_pass_is_queued_last_so_it_lands_on_top(tmp_path):
    def detail(method, url, kwargs):
        jid = url.rstrip("/").rsplit("/", 1)[-1]
        text = {"2": "Excel reporting.", "3": "Python, PyTorch, LLM, RAG, AWS, SQL. Visa sponsorship available."}
        return gh_detail(text.get(jid, ""))
    routes = {GH_DETAIL: detail, GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    log = []
    routes[SHEET] = sheet_route(log)
    session = FakeSession(routes)
    values = {"SHEET_CONNECTOR_URL": SHEET, "SHEET_CONNECTOR_KEY": "k", "FAST_WATCH_OUTREACH_TAB": "false"}
    watcher(tmp_path, session, Sent(), **values).run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (3, "Machine Learning Engineer", "Remote - US"),
                              (2, "Data Scientist II", "Austin, TX"))
    sent = Sent()
    watcher(tmp_path, session, sent, **values).run_once()
    queued = [b["url"].rsplit("/", 1)[-1] for b in log if b["action"] == "queue"]
    assert queued == ["2", "3"]                       # best (3) last, so it is row 2
    notes = [b["notes"] for b in log if b["action"] == "queue"]
    assert notes[1].startswith("FAST p") and int(notes[1].split()[1][1:]) > int(notes[0].split()[1][1:])
    assert "Match " in sent.messages[-1][1]


def test_excluded_title_alerts_as_low_match_and_is_not_queued(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    log = []
    routes[SHEET] = sheet_route(log)
    session = FakeSession(routes)
    values = {"SHEET_CONNECTOR_URL": SHEET, "SHEET_CONNECTOR_KEY": "k"}
    watcher(tmp_path, session, Sent(), **values).run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (4, "Data Science Manager", "Remote - US"))
    sent = Sent()
    summary = watcher(tmp_path, session, sent, **values).run_once()
    assert summary["skipped_low_match"] == 1 and log == []
    title, text, jobs = sent.messages[0]
    assert title == "Low match: Data Science Manager at Acme"
    assert "not queued (excluded title: manager)" in text
    assert jobs[0]["ntfy_tags"] == "fastjob,lowmatch" and "ntfy_actions" not in jobs[0]


def test_min_score_setting(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX"))}
    session = FakeSession(routes)
    sent = Sent()
    watcher(tmp_path, session, sent, FAST_WATCH_MIN_SCORE="99").run_once()
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (2, "ML Engineer", "Remote - US"))
    summary = watcher(tmp_path, session, sent, FAST_WATCH_MIN_SCORE="99").run_once()
    assert summary["skipped_low_match"] == 1
    assert sent.messages[0][0].startswith("Low match: ")


# --------------------------------------------------------------------- sheet-only mode
# No alert channel, only the sheet (Naveen's choice, Dec 28). Before this, every
# handled job counted as "alert not sent" and was queued again on the next
# passes, so a job the applying agent had already taken out of New Jobs could
# be queued twice.
def sheet_only(tmp_path, session, now=NOW, **values):
    values.setdefault("SHEET_CONNECTOR_URL", SHEET)
    values.setdefault("SHEET_CONNECTOR_KEY", "k")
    return FastWatcher(config(tmp_path, JOB_ALERTS_CHANNEL="", **values), boards=[GH],
                       session=session, now=lambda: now)


def _queue_calls(session):
    return [c for c in session.calls
            if c[1].startswith(SHEET) and json.loads(c[2]["data"])["action"] == "queue"]


def test_sheet_only_queues_a_job_once(tmp_path):
    routes = {GH_DETAIL: gh_detail("We sponsor visas."), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX")),
              SHEET: Resp({"ok": True, "status": "added", "row": 2})}
    session = FakeSession(routes)
    sheet_only(tmp_path, session).run_once()  # baseline
    routes[GH_LIST] = gh_list((1, "Data Scientist", "Austin, TX"), (2, "ML Engineer", "Remote - US"))
    summary = sheet_only(tmp_path, session).run_once()
    assert summary["queued"] == 1 and summary["alerted"] == 0
    assert "Acme|2" in fast_watch.handled_keys(tmp_path / "fast.json")
    for _ in range(3):
        sheet_only(tmp_path, session).run_once()
    assert len(_queue_calls(session)) == 1


def test_sheet_only_counts_an_already_queued_answer_as_done(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list(),
              SHEET: Resp({"ok": True, "status": "queued-already"})}
    session = FakeSession(routes)
    sheet_only(tmp_path, session).run_once()
    routes[GH_LIST] = gh_list((3, "Data Scientist", "Ohio"))
    for _ in range(3):
        sheet_only(tmp_path, session).run_once()
    assert len(_queue_calls(session)) == 1


def test_sheet_only_retries_only_a_failed_push(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list(), SHEET: RuntimeError("timeout")}
    session = FakeSession(routes)
    sheet_only(tmp_path, session).run_once()
    routes[GH_LIST] = gh_list((4, "Data Scientist", "Ohio"))
    sheet_only(tmp_path, session).run_once()
    assert "Acme|4" not in fast_watch.handled_keys(tmp_path / "fast.json")
    routes[SHEET] = Resp({"ok": True, "status": "added", "row": 2})
    summary = sheet_only(tmp_path, session).run_once()
    assert summary["queued"] == 1
    assert "Acme|4" in fast_watch.handled_keys(tmp_path / "fast.json")
    sheet_only(tmp_path, session).run_once()
    assert len(_queue_calls(session)) == 2  # the failed try and the one that worked


def test_sheet_only_failed_push_gives_up_after_three_tries(tmp_path):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list(), SHEET: RuntimeError("down")}
    session = FakeSession(routes)
    sheet_only(tmp_path, session).run_once()
    routes[GH_LIST] = gh_list((5, "Data Scientist", "Ohio"))
    for _ in range(6):
        sheet_only(tmp_path, session).run_once()
    assert len(_queue_calls(session)) == fast_watch.MAX_ALERT_TRIES


def test_sheet_only_skipped_job_is_not_read_again(tmp_path):
    routes = {GH_DETAIL: gh_detail("We are unable to sponsor visas for this role."), GH_LIST: gh_list(),
              SHEET: AssertionError("must not queue")}
    session = FakeSession(routes)
    sheet_only(tmp_path, session).run_once()
    routes[GH_LIST] = gh_list((6, "AI Engineer", "Columbus, OH"))
    summary = sheet_only(tmp_path, session).run_once()
    assert summary["skipped_no_sponsor"] == 1
    sheet_only(tmp_path, session).run_once()
    details = [c for c in session.calls if c[1].startswith(GH_DETAIL)]
    assert len(details) == 1


def test_sheet_only_daily_summary_is_logged_once(tmp_path, caplog):
    routes = {GH_DETAIL: gh_detail(""), GH_LIST: gh_list((1, "Data Scientist", "Austin, TX")),
              SHEET: Resp({"ok": True, "status": "added", "row": 2})}
    session = FakeSession(routes)
    sheet_only(tmp_path, session).run_once()
    day2 = NOW + timedelta(hours=17)
    with caplog.at_level("INFO", logger="job_tracker.fast_watch"):
        for _ in range(3):
            sheet_only(tmp_path, session, now=day2).run_once()
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Job watcher, 2026-12-11")]
    assert len(lines) == 1
    assert "jobs alerted" not in lines[0] and "added to New Jobs" in lines[0]


# --------------------------------------------------------------------- time zone on Python 3.8
# zoneinfo needs Python 3.9+, and the Oracle server runs 3.8. local() used to
# fall back to UTC silently there, so the 7-22 window ran about 2 AM-6 PM ET.
@pytest.fixture
def no_zoneinfo(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "zoneinfo", None)  # "import zoneinfo" now raises ImportError


@pytest.mark.parametrize("utc_hour,expected", [(11, False), (12, True), (23, True), (3, True), (4, False)])
def test_hours_window_in_eastern_time_without_zoneinfo(tmp_path, no_zoneinfo, utc_hour, expected):
    pytest.importorskip("pytz")
    cfg = config(tmp_path, FAST_WATCH_HOURS="7-22")
    assert type(cfg.tz).__module__.startswith("pytz")
    when = (datetime(2026, 12, 11, utc_hour, tzinfo=timezone.utc) if utc_hour >= 5
            else datetime(2026, 12, 12, utc_hour, tzinfo=timezone.utc))
    assert cfg.in_window(when) is expected


def test_daylight_saving_without_zoneinfo(tmp_path, no_zoneinfo):
    pytest.importorskip("pytz")
    cfg = config(tmp_path)
    assert cfg.local(datetime(2026, 7, 1, 11, tzinfo=timezone.utc)).hour == 7    # EDT, UTC-4
    assert cfg.local(datetime(2026, 12, 1, 11, tzinfo=timezone.utc)).hour == 6   # EST, UTC-5
    # 2026-03-08 is the switch day: 06:59 UTC is 01:59 EST, 07:00 UTC is 03:00 EDT
    assert cfg.local(datetime(2026, 3, 8, 6, 59, tzinfo=timezone.utc)).strftime("%H:%M") == "01:59"
    assert cfg.local(datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc)).strftime("%H:%M") == "03:00"
    # the daily summary's day follows New York, not UTC
    assert cfg.local(datetime(2026, 12, 12, 3, tzinfo=timezone.utc)).strftime("%Y-%m-%d") == "2026-12-11"


def test_unknown_time_zone_is_a_check_problem_not_silent_utc(tmp_path, monkeypatch, caplog):
    import sys
    monkeypatch.setitem(sys.modules, "zoneinfo", None)
    monkeypatch.setitem(sys.modules, "pytz", None)
    with caplog.at_level("ERROR", logger="job_tracker.fast_watch"):
        cfg = config(tmp_path, SHEET_CONNECTOR_URL=SHEET, SHEET_CONNECTOR_KEY="k")
    assert cfg.tz is None
    assert sum("could not be loaded" in r.getMessage() for r in caplog.records) == 1
    session = FakeSession({SHEET: Resp({"ok": True, "queued": 0})})
    lines = fast_watch.check_setup(cfg, FastWatcher(cfg, boards=[GH], session=session), session)
    assert any(l.startswith("PROBLEM time zone America/New_York") for l in lines)


def test_check_shows_the_local_time(tmp_path):
    cfg = config(tmp_path, SHEET_CONNECTOR_URL=SHEET, SHEET_CONNECTOR_KEY="k")
    session = FakeSession({SHEET: Resp({"ok": True, "queued": 0})})
    lines = fast_watch.check_setup(cfg, FastWatcher(cfg, boards=[GH], session=session), session)
    assert any(l.startswith("OK      time zone America/New_York: now ") for l in lines)


# --------------------------------------------------------------------- pacing
def test_pacer_spaces_one_ats_and_leaves_others_alone():
    clock = [100.0]
    slept = []

    def sleep(seconds):
        slept.append(round(seconds, 3))

    pacer = fast_watch.Pacer(0.3, clock=lambda: clock[0], sleep=sleep)
    for _ in range(3):
        pacer.wait("greenhouse")
    pacer.wait("lever")
    assert slept == [0.3, 0.6]  # second and third Greenhouse reads wait; Lever goes at once


def test_board_reads_go_through_the_pacer(tmp_path):
    session = FakeSession({"https://boards-api.greenhouse.io": gh_list(),
                           "https://api.ashbyhq.com": Resp({"jobs": []})})
    w = watcher(tmp_path, session, boards=(GH, ASH, Board("greenhouse", "beta", "Beta")))
    seen = []
    w.pacer.wait = seen.append
    w.run_once()
    assert sorted(seen) == ["ashby", "greenhouse", "greenhouse"]


def test_pace_setting(tmp_path):
    assert config(tmp_path).pace_seconds == 0.3
    assert config(tmp_path, FAST_WATCH_PACE_SECONDS="0").pace_seconds == 0.0
