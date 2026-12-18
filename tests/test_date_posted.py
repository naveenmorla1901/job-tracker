"""Reading a scraper's date_posted, and what to store when it can't be read.

No database or third-party packages needed: these cover app/job_window.py.
"""
from datetime import date, datetime

from app.job_window import parse_posted_date, resolve_date_posted

NOW = datetime(2026, 12, 18, 15, 30)
STORED = datetime(2026, 11, 2)


def test_parses_iso_and_common_formats():
    expected = date(2026, 12, 5)
    for value in (
        "2026-12-05",
        "2026-12-05T10:00:00Z",
        "2026-12-05T10:00:00.000+0000",
        "12/05/2026",
        "Dec 5, 2026",
        "December 5, 2026",
        "5 Dec 2026",
        datetime(2026, 12, 5, 9, 0),
        date(2026, 12, 5),
    ):
        assert parse_posted_date(value) == expected, value


def test_parses_unix_timestamps():
    # 2026-12-05 12:00 UTC, in seconds and in milliseconds
    assert parse_posted_date("1796472000") == date(2026, 12, 5)
    assert parse_posted_date("1796472000000") == date(2026, 12, 5)


def test_unreadable_or_missing_dates_are_none():
    for value in (None, "", "N/A", "n/a", "Posted 3 days ago", "Today", "soon"):
        assert parse_posted_date(value) is None, value


def test_known_date_wins_over_stored_date():
    assert resolve_date_posted("2026-12-05", existing=STORED, now=NOW) == datetime(2026, 12, 5)
    assert resolve_date_posted("Dec 5, 2026", existing=None, now=NOW) == datetime(2026, 12, 5)


def test_unreadable_date_keeps_stored_date_instead_of_now():
    for value in (None, "", "N/A", "Posted 3 days ago"):
        assert resolve_date_posted(value, existing=STORED, now=NOW) == STORED, value


def test_new_job_without_date_uses_first_seen_time():
    assert resolve_date_posted(None, existing=None, now=NOW) == NOW
    assert resolve_date_posted("N/A", existing=None, now=NOW) == NOW
