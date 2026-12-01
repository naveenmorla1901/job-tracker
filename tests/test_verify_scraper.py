"""Unit tests for the scraper verification helper."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import requests

from scripts import verify_scraper as verify


def test_date_summary_counts_window_older_and_missing():
    today = datetime.now(timezone.utc).date()
    jobs = [
        {"date_posted": today.isoformat()},
        {"date_posted": (today - timedelta(days=30)).isoformat()},
        {"date_posted": "N/A"},
        {"date_posted": None},
    ]

    summary = verify._date_summary(jobs, days=8)

    assert summary == {"within_window": 1, "older": 1, "missing": 2}


def test_workday_board_check_skips_non_workday_scrapers():
    module = SimpleNamespace(API_URL="https://boards.greenhouse.io/acme")

    assert verify._workday_board_check(module) is None


def test_workday_board_check_reads_total(monkeypatch):
    class _Response:
        status_code = 200
        text = '{"total": 42, "jobPostings": [{"title": "Data Scientist"}]}'

        def json(self):
            return {"total": 42, "jobPostings": [{"title": "Data Scientist"}]}

    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: _Response())
    module = SimpleNamespace(
        API_URL="https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs",
        BASE_URL="https://acme.wd5.myworkdayjobs.com/en-US/External",
    )

    result = verify._workday_board_check(module)

    assert result["ok"]
    assert result["total"] == 42
    assert result["sample_titles"] == ["Data Scientist"]


def test_workday_board_check_reports_bad_status(monkeypatch):
    class _Response:
        status_code = 404
        text = "not found"

        def json(self):
            raise AssertionError("should not parse a failed response")

    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: _Response())
    module = SimpleNamespace(
        API_URL="https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs",
        BASE_URL="https://acme.wd5.myworkdayjobs.com/en-US/External",
    )

    result = verify._workday_board_check(module)

    assert result["ok"] is False
    assert result["status_code"] == 404


def test_load_scraper_returns_module_and_callable():
    module, function = verify._load_scraper("choa")

    assert module.__name__ == "app.scrapers.choa"
    assert callable(function)
    assert function.__name__ == "get_choa_jobs"
