from datetime import datetime

from app import scraper_health
from app.scheduler import jobs


def test_skipped_requests_are_not_reported_as_rate_limited():
    status, message = jobs.classify_run(
        0, ["499 Client Error: Workday request skipped, no proxy free"], None, 7
    )
    assert status == "skipped"
    assert scraper_health.classify_error(message) == "skipped"
    now = datetime(2026, 12, 14)
    assert scraper_health.assess(status, message, None, now, now)[0] == "skipped"


def test_skipped_requests_make_a_run_with_jobs_partial():
    status, message = jobs.classify_run(3, [], None, 1)
    assert status == "partial"
    now = datetime(2026, 12, 14)
    assert scraper_health.assess(status, message, now, now, now)[0] == "skipped"


def test_workday_boards_are_scheduled_at_their_own_hours(monkeypatch):
    monkeypatch.setattr(jobs, "SCRAPER_SCHEDULE_HOURS", "4,7,10,13")
    monkeypatch.setattr(jobs, "WORKDAY_SCHEDULE_HOURS", "4,13")
    assert jobs._split_schedule_hours() == ("4,13", "7,10")


def test_workday_is_never_dropped_by_a_bad_hour_list(monkeypatch):
    monkeypatch.setattr(jobs, "SCRAPER_SCHEDULE_HOURS", "4,7")
    monkeypatch.setattr(jobs, "WORKDAY_SCHEDULE_HOURS", "22")
    assert jobs._split_schedule_hours() == ("4,7", "")
