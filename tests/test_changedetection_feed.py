"""changedetection.io finds on the tracker: app/changedetection_feed.py.

The first half needs no database. The second half (marked by importorskip)
uses in-memory SQLite like the other DB tests.
"""
import json
from datetime import datetime, timedelta

import pytest

from app import changedetection_feed as feed
from app.job_sources import FOUND_BY_KEY, SOURCE_CHANGEDETECTION

ABERCROMBIE_CXS = "https://abercrombie.wd108.myworkdayjobs.com/wday/cxs/abercrombie/anf/jobs"
OTHER_CXS = "https://globex.wd5.myworkdayjobs.com/wday/cxs/globex/Careers/jobs"
SEEN = datetime(2026, 12, 22, 15, 0)


def _posting(title, req, posted="Posted Today", location="Columbus, Ohio"):
    return {
        "title": title,
        "externalPath": f"/job/Columbus-Ohio/{title.replace(' ', '-')}_{req}",
        "postedOn": posted,
        "locationsText": location,
    }


SNAPSHOT = [
    _posting("Senior Data Scientist", "JR100"),
    _posting("Assistant Manager - Easton Town Center", "JR101"),
    _posting("Machine Learning Engineer", "JR102", "Posted 3 Days Ago", "Remote"),
    _posting("AI Engineer, LLM", "JR103", "Posted 30+ Days Ago"),
    _posting("Senior Data Scientist", "JR100"),  # Workday repeats a job sometimes
]


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
def test_parse_cxs_url():
    assert feed.parse_cxs_url(ABERCROMBIE_CXS) == {
        "host": "abercrombie.wd108.myworkdayjobs.com", "tenant": "abercrombie", "site": "anf"}
    assert feed.parse_cxs_url(ABERCROMBIE_CXS + "/") is not None
    assert feed.parse_cxs_url("https://news.ycombinator.com/") is None
    assert feed.parse_cxs_url("https://abercrombie.wd108.myworkdayjobs.com/en-US/anf") is None


def test_board_base_url_prefers_the_scrapers_own_base_url():
    # app/scrapers/abercrombie.py sets BASE_URL, so links match the tracker's rows
    assert feed.board_base_url(ABERCROMBIE_CXS, "abercrombie") == \
        "https://abercrombie.wd108.myworkdayjobs.com/en-US/anf"
    assert feed.board_base_url(OTHER_CXS, "no_such_scraper") == \
        "https://globex.wd5.myworkdayjobs.com/en-US/Careers"
    assert feed.board_base_url(OTHER_CXS, "../etc/passwd") == \
        "https://globex.wd5.myworkdayjobs.com/en-US/Careers"
    assert feed.board_base_url("https://example.com/", "abercrombie") is None


@pytest.mark.parametrize("text,count", [
    (json.dumps(SNAPSHOT, indent=4), 5),
    (json.dumps([SNAPSHOT[:2], SNAPSHOT[2:3]]), 3),           # jq gave several results
    (json.dumps({"total": 2, "jobPostings": SNAPSHOT[:2]}), 2),  # raw CXS reply
    ("noise before\n" + json.dumps(SNAPSHOT[:1]), 1),
    ("  Security Check\n  Support ID: abc - Client IP: 1.2.3.4", 0),
    ("", 0),
    ("[]", 0),
    (json.dumps([{"title": "No path"}]), 0),
])
def test_parse_snapshot(text, count):
    assert len(feed.parse_snapshot(text)) == count


def test_select_jobs_keeps_recent_ds_ml_ai_titles_once():
    base = "https://acme.wd1.myworkdayjobs.com/en-US/Careers"
    jobs = feed.select_jobs(SNAPSHOT, base, SEEN, days=7)
    assert [j["job_id"] for j in jobs] == ["JR100", "JR102"]
    first, second = jobs
    assert first["job_title"] == "Senior Data Scientist"
    assert first["job_url"] == base + SNAPSHOT[0]["externalPath"]
    assert first["date_posted"] == "2026-12-22"
    assert second["date_posted"] == "2026-12-19"  # 3 days before the snapshot, not today
    assert second["location"] == "Remote"
    # a wider window lets the 30+ day posting through
    assert "JR103" in {j["job_id"] for j in feed.select_jobs(SNAPSHOT, base, SEEN, days=60)}


@pytest.mark.parametrize("message,bucket", [
    ("Error - Request returned a HTTP error code 429 (Access denied or blocked)",
     "blocked by Workday (429 / security check)"),
    ("Security Check", "blocked by Workday (429 / security check)"),
    ("Error - Request returned a HTTP error code 404 (Page not found)", "board gone (404 / 410)"),
    ("Error - Request returned a HTTP error code 422", "bad request (400 / 422)"),
    ("Error - Request returned a HTTP error code 503", "server error (5xx)"),
    ("Read timed out. (read timeout=45)", "timeout or connection"),
    ("Warning, no filters were found, no change detection ran", "filter found nothing"),
    ("something new", "other"),
])
def test_error_bucket(message, bucket):
    assert feed.error_bucket(message) == bucket


def test_summarize_errors_counts_only_failing_workday_watches():
    watches = {
        "a": {"title": "abbott", "url": ABERCROMBIE_CXS, "last_error": "HTTP error code 429"},
        "b": {"title": "abinbev", "url": OTHER_CXS, "last_error": "HTTP error code 429"},
        "c": {"title": "globex", "url": OTHER_CXS, "last_error": "HTTP error code 404"},
        "d": {"title": "fine", "url": OTHER_CXS, "last_error": False},
        "e": {"title": "hn", "url": "https://news.ycombinator.com/", "last_error": "HTTP error code 429"},
    }
    groups = feed.summarize_errors(watches)
    assert list(groups) == ["blocked by Workday (429 / security check)", "board gone (404 / 410)"]
    assert sorted(groups["blocked by Workday (429 / security check)"]) == ["abbott", "abinbev"]


def test_load_settings_reads_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("CHANGEDETECTION_API_KEY", raising=False)
    monkeypatch.delenv("CHANGEDETECTION_URL", raising=False)
    path = tmp_path / "changedetection.env"
    assert feed.load_settings(path) == (feed.DEFAULT_URL, None)
    path.write_text("# comment\nCHANGEDETECTION_API_KEY='k123'\nCHANGEDETECTION_URL=http://h:5000/\n")
    assert feed.load_settings(path) == ("http://h:5000", "k123")
    monkeypatch.setenv("CHANGEDETECTION_API_KEY", "from-env")
    assert feed.load_settings(path)[1] == "from-env"


class FakeClient:
    def __init__(self, watches, snapshots):
        self._watches = watches
        self._snapshots = snapshots

    def watches(self):
        return self._watches

    def latest_snapshot(self, uuid):
        value = self._snapshots[uuid]
        if isinstance(value, Exception):
            raise value
        return value


class _NotFound(Exception):
    class response:
        status_code = 404


def _watches():
    changed = (SEEN - datetime(1970, 1, 1)).total_seconds()
    return {
        "u1": {"title": "abercrombie", "url": ABERCROMBIE_CXS, "paused": False,
               "last_changed": changed},
        "u2": {"title": "globex", "url": OTHER_CXS, "paused": True},
        "u3": {"title": "blocked", "url": OTHER_CXS, "paused": False},
        "u4": {"title": "new", "url": OTHER_CXS, "paused": False},
        "u5": {"title": "hn", "url": "https://news.ycombinator.com/", "paused": False},
    }


def test_read_candidates_reads_each_workday_watch():
    client = FakeClient(_watches(), {
        "u1": json.dumps(SNAPSHOT),
        "u3": "Security Check",
        "u4": _NotFound(),
    })
    result = feed.read_candidates(client, days=7, company_name=lambda slug: f"Co {slug}",
                                  now=SEEN + timedelta(hours=1))
    assert (result.watches, result.workday_watches, result.paused) == (5, 4, 1)
    assert (result.no_snapshot, result.unreadable, result.postings) == (1, 1, 5)
    assert [c.job["job_id"] for c in result.candidates] == ["JR100", "JR102"]
    candidate = result.candidates[0]
    assert candidate.company == "Co abercrombie"
    assert candidate.job[FOUND_BY_KEY] == SOURCE_CHANGEDETECTION
    assert candidate.job["changedetection_watch"] == "u1"
    assert candidate.job["job_url"].startswith("https://abercrombie.wd108.myworkdayjobs.com/en-US/anf/job/")
    assert result.problems == []


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
def _db():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.models import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _candidates(company="Acme"):
    base = "https://acme.wd1.myworkdayjobs.com/en-US/Careers"
    jobs = feed.select_jobs(SNAPSHOT, base, SEEN, days=7)
    for job in jobs:
        job[FOUND_BY_KEY] = SOURCE_CHANGEDETECTION
    return [feed.Candidate(company, "acme", "u1", job) for job in jobs]


def test_add_candidates_inserts_new_jobs_with_the_marker():
    db = _db()
    from app.db.models import Job

    counts = feed.add_candidates(db, _candidates(), now=SEEN)
    assert counts["added"] == 2
    rows = {r.job_id: r for r in db.query(Job).all()}
    assert set(rows) == {"JR100", "JR102"}
    row = rows["JR102"]
    assert row.company == "Acme" and row.is_active
    assert row.date_posted == datetime(2026, 12, 19)
    assert row.first_seen == SEEN
    assert row.raw_data[FOUND_BY_KEY] == SOURCE_CHANGEDETECTION
    assert "posted_age_days" not in row.raw_data

    again = feed.add_candidates(db, _candidates(), now=SEEN)
    assert again["added"] == 0 and again["already in tracker"] == 2
    assert db.query(Job).count() == 2


def test_add_candidates_skips_jobs_the_tracker_already_has():
    db = _db()
    from app.db.models import Job

    candidates = _candidates()
    by_id, by_url = candidates
    db.add(Job(job_id=by_id.job["job_id"], job_title="Senior Data Scientist", location="x",
               job_url="https://elsewhere/1", company="Acme", is_active=True))
    db.add(Job(job_id="other-format-id", job_title="ML Engineer", location="y",
               job_url=by_url.job["job_url"].replace("/en-US/", "/"), company="Acme",
               is_active=True))
    db.commit()
    counts = feed.add_candidates(db, candidates, now=SEEN)
    assert counts == {"already in tracker": 2}
    assert db.query(Job).count() == 2
    # the tracker's own rows are untouched
    assert all(not (r.raw_data or {}).get(FOUND_BY_KEY) for r in db.query(Job).all())


def test_add_candidates_dry_run_writes_nothing():
    db = _db()
    from app.db.models import Job

    counts = feed.add_candidates(db, _candidates(), dry_run=True, now=SEEN)
    assert counts["added"] == 2
    assert db.query(Job).count() == 0


def test_a_later_scrape_keeps_the_change_detection_tag():
    db = _db()
    from app.db.crud import get_or_create_role, keep_found_by, upsert_job
    from app.db.models import Job

    feed.add_candidates(db, _candidates(), now=SEEN)
    role = get_or_create_role(db, "Data Scientist")
    scraped = {"job_id": "JR100", "job_title": "Senior Data Scientist",
               "location": "Columbus, Ohio", "job_url": "https://x/JR100",
               "date_posted": "2026-12-22", "description": "Python and SQL"}
    is_new, job, _ = upsert_job(db, scraped, "Acme", role)
    db.commit()
    assert not is_new
    row = db.query(Job).filter(Job.job_id == "JR100").one()
    assert row.raw_data[FOUND_BY_KEY] == SOURCE_CHANGEDETECTION
    assert row.description == "Python and SQL"
    assert keep_found_by(None, {"a": 1}) == {"a": 1}
    assert keep_found_by({FOUND_BY_KEY: "x"}, {FOUND_BY_KEY: "y"}) == {FOUND_BY_KEY: "y"}


def test_latest_lists_and_filters_change_detection_finds():
    db = _db()
    pytest.importorskip("fastapi")
    from fastapi import HTTPException

    from app.api.endpoints.jobs import get_latest_jobs
    from app.db.models import Job

    now = datetime.utcnow()
    today = datetime(now.year, now.month, now.day)
    db.add(Job(job_id="S1", job_title="Data Scientist", location="New York, NY",
               job_url="https://example.com/S1", company="Acme", date_posted=today,
               first_seen=now, is_active=True, raw_data={"job_id": "S1"}))
    db.add(Job(job_id="C1", job_title="Machine Learning Engineer", location="Remote",
               job_url="https://example.com/C1", company="Acme", date_posted=today,
               first_seen=now, is_active=True,
               raw_data={"job_id": "C1", FOUND_BY_KEY: SOURCE_CHANGEDETECTION}))
    db.add(Job(job_id="N1", job_title="Data Scientist II", location="Austin, TX",
               job_url="https://example.com/N1", company="Acme", date_posted=today,
               first_seen=now, is_active=True, raw_data=None))
    db.commit()
    params = dict(hours=72, family=None, company=None, search=None, since=None,
                  sort="posted", location_scope="any", sponsorship="any", level=None,
                  limit=500, offset=0)

    everything = get_latest_jobs(db=db, **params)
    by_id = {j["job_id"]: j for j in everything["jobs"]}
    assert set(by_id) == {"S1", "C1", "N1"}
    assert by_id["C1"]["found_by"] == SOURCE_CHANGEDETECTION
    assert by_id["S1"]["found_by"] is None and by_id["N1"]["found_by"] is None
    # every known source is counted, those with no rows as 0
    assert everything["source_counts"][SOURCE_CHANGEDETECTION] == 1
    assert sum(everything["source_counts"].values()) == 1

    only = get_latest_jobs(db=db, source=SOURCE_CHANGEDETECTION, **params)
    assert [j["job_id"] for j in only["jobs"]] == ["C1"]
    with pytest.raises(HTTPException):
        get_latest_jobs(db=db, source="sheet", **params)


def test_dashboard_params_add_the_source_filter():
    pytest.importorskip("streamlit")
    from dashboard_components.latest_jobs_page import build_params

    assert ("source", "changedetection") in build_params(72, ["Data Science"], "posted",
                                                          source="changedetection")
    assert all(name != "source" for name, _ in build_params(72, ["Data Science"], "posted"))
