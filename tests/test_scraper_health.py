"""Scraper health: plain-English verdicts on top of raw run statuses."""
from datetime import datetime, timedelta
from unittest import mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import scraper_health as sh
from app.api.endpoints.stats import get_scraper_runs
from app.dashboard.logs import scraper_rows
from app.db.models import Base, ScraperRun

NOW = datetime(2026, 12, 11, 18, 0, 0)
EMPTY_MSG = "Ran without errors but returned 0 jobs for the searched roles"


def _days(n):
    return NOW - timedelta(days=n)


@pytest.mark.parametrize("status,message,last_jobs,first_run,health,kind", [
    ("success", None, _days(0), _days(30), sh.WORKING, None),
    ("partial", "Error fetching details: 429 Client Error: Too Many Requests",
     _days(0), _days(30), sh.RATE_LIMITED, "rate_limited"),
    ("partial", "Error fetching details: ReadTimeout", _days(0), _days(30), sh.DEGRADED, "timeout"),
    ("failure", "Error fetching Data Scientist jobs: 429 Client Error", _days(3), _days(30),
     sh.RATE_LIMITED, "rate_limited"),
    ("failure", "404 Client Error: Not Found for url", _days(3), _days(30), sh.BROKEN, "not_found"),
    ("failure", "something odd", None, _days(30), sh.BROKEN, "other"),
    ("empty", EMPTY_MSG, _days(5), _days(60), sh.QUIET, None),
    ("empty", EMPTY_MSG, _days(40), _days(60), sh.STALE, None),
    ("empty", EMPTY_MSG, None, _days(60), sh.STALE, None),
    ("empty", EMPTY_MSG, None, _days(2), sh.QUIET, None),
    ("never_run", None, None, None, sh.NEVER_RUN, None),
    ("unavailable", "Workday maintenance", None, _days(10), sh.UNAVAILABLE, None),
    ("interrupted", "Process stopped", _days(1), _days(10), sh.INTERRUPTED, None),
])
def test_assess(status, message, last_jobs, first_run, health, kind):
    got_health, reason, got_kind = sh.assess(status, message, last_jobs, first_run, NOW)
    assert (got_health, got_kind) == (health, kind)
    assert reason


def test_stale_reason_says_how_long():
    _, reason, _ = sh.assess("empty", EMPTY_MSG, _days(40), _days(90), NOW)
    assert reason == "No jobs for 40 days."
    _, reason, _ = sh.assess("empty", EMPTY_MSG, None, _days(30), NOW)
    assert "never returned a job in 30 days" in reason


def test_summarize_groups_attention_by_cause():
    rows = [
        {"health": sh.RATE_LIMITED, "error_kind": "rate_limited"},
        {"health": sh.RATE_LIMITED, "error_kind": "rate_limited"},
        {"health": sh.BROKEN, "error_kind": "not_found"},
        {"health": sh.QUIET, "error_kind": None},
        {"health": sh.WORKING, "error_kind": None},
    ]
    summary = sh.summarize(rows)
    assert summary["healthy"] == 2
    assert summary["needs_attention"] == 3
    assert list(summary["by_error_kind"]) == ["rate_limited", "not_found"]
    assert summary["healthy_rate"] == 40.0


def test_history_line():
    assert sh.history_line({"success": 2, "partial": 1, "empty": 1, "failure": 2}) == "3 ok · 1 empty · 2 failed"
    assert sh.history_line({}) == "no runs"


def test_scraper_runs_endpoint_adds_health_and_history():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    now = datetime.utcnow()

    def run(name, status, days_ago, message=None, added=0):
        start = now - timedelta(days=days_ago)
        db.add(ScraperRun(scraper_name=name, status=status, start_time=start,
                          end_time=start + timedelta(minutes=1), error_message=message,
                          jobs_added=added))

    run("quietco", "success", 4, added=3)
    run("quietco", "empty", 0, EMPTY_MSG)
    run("staleco", "empty", 60, EMPTY_MSG)
    run("staleco", "empty", 0, EMPTY_MSG)
    run("brokenco", "failure", 0, "Error: 404 Client Error: Not Found")
    db.commit()

    registered = {"quietco": None, "staleco": None, "brokenco": None, "newco": None}
    with mock.patch("app.scrapers.get_all_scrapers", return_value=registered):
        data = get_scraper_runs(db=db)

    by_name = {s["scraper_name"]: s for s in data["scrapers"]}
    assert by_name["quietco"]["health"] == sh.QUIET
    assert by_name["quietco"]["last_jobs_at"]
    assert by_name["quietco"]["recent_runs"] == {"success": 1, "empty": 1}
    assert by_name["staleco"]["health"] == sh.STALE
    assert by_name["brokenco"]["health"] == sh.BROKEN
    assert by_name["brokenco"]["error_kind"] == "not_found"
    assert by_name["newco"]["health"] == sh.NEVER_RUN
    health = data["summary"]["health"]
    assert health["by_health"][sh.STALE] == 1
    assert health["needs_attention"] == 1
    assert health["silent"] == 1

    rows = scraper_rows(data["scrapers"], now)
    assert [r["Scraper"] for r in rows][:2] == ["brokenco", "staleco"]  # most urgent first
    quiet = next(r for r in rows if r["Scraper"] == "quietco")
    assert quiet["Last returned jobs"] == "3d ago"
    assert quiet["Last 7 days"] == "1 ok · 1 empty"
