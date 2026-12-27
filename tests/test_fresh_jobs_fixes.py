"""Bugs that changed which jobs the site shows as fresh (Dec 27 review).

The pure tests run anywhere; the /jobs/latest test needs sqlalchemy and
fastapi and is skipped without them.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import job_window


# 1. BambooHR boards publish no posting date. The fetcher stamped every job
#    with today's date on every scrape, and a readable scraper date always wins
#    in upsert_job, so old BambooHR jobs looked posted today, every day.
def test_bamboohr_jobs_carry_no_made_up_date(monkeypatch):
    from app.scrapers import ats_boards

    class Resp:
        def __init__(self, payload=None, text=""):
            self._payload, self.text = payload, text

        def json(self):
            return self._payload

        def raise_for_status(self):
            pass

    payload = {"result": [{"id": "7", "jobOpeningName": "Data Scientist",
                           "location": {"city": "Columbus", "state": "Ohio"}}]}

    def fake_get(url, *args, **kwargs):
        return Resp(text="<html></html>") if url.endswith("/careers/7") else Resp(payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)
    jobs = ats_boards.fetch_bamboohr_jobs("acme", ["Data Scientist"], days=7)["Data Scientist"]
    assert [j["job_id"] for j in jobs] == ["7"]          # still found
    assert jobs[0]["date_posted"] is None                # no invented "today"
    # upsert_job then keeps the stored date, or first_seen for a new row
    existing = datetime(2026, 11, 2)
    assert job_window.resolve_date_posted(jobs[0]["date_posted"], existing) == existing


# 2. A date in the future (a time-zone slip, or a closing date read as the
#    posting date) kept a job inside every "posted in the last N hours" window
#    until that day came, pinned to the top of the newest list.
def test_future_posting_dates_are_not_trusted():
    now = datetime(2026, 12, 27, 15, 0)
    existing = datetime(2026, 12, 20)
    assert job_window.resolve_date_posted("2027-01-15", existing, now) == existing
    assert job_window.resolve_date_posted("2027-01-15", None, now) == now
    # tomorrow's date is allowed: boards ahead of UTC publish it legitimately
    assert job_window.resolve_date_posted("2026-12-28", None, now) == datetime(2026, 12, 28)
    assert job_window.resolve_date_posted("2026-12-27", None, now) == datetime(2026, 12, 27)


# 4. The newest list showed the same posting twice when two scrapers (or a
#    scraper and an importer) stored it under different ids.
def test_latest_dedupe_key():
    from app.job_dedupe import dupe_keys as _latest_dupe_keys

    a = _latest_dupe_keys("https://boards.greenhouse.io/acme/jobs/1?gh_src=x", "Acme", "ML Engineer", "NYC")
    b = _latest_dupe_keys("https://job-boards.greenhouse.io/acme/jobs/1", "ACME", "Other", "NYC")
    c = _latest_dupe_keys("https://acme.com/careers/9", "acme ", "ml engineer", "nyc")
    assert a[0] == b[0]                 # same link, other host spelling
    assert a[1] == c[1]                 # same company, title and place
    assert _latest_dupe_keys("", "Acme", "ML", "NYC")[0] is None


def test_latest_hides_duplicate_postings():
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("fastapi")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.api.endpoints.jobs import get_latest_jobs
    from app.db.models import Base, Job

    db = sessionmaker(bind=create_engine("sqlite:///:memory:"))()
    Base.metadata.create_all(db.get_bind())
    now = datetime.utcnow()
    today = datetime(now.year, now.month, now.day)
    rows = [
        ("A1", "Acme", "https://boards.greenhouse.io/acme/jobs/1"),
        ("gh-1", "Acme", "https://job-boards.greenhouse.io/acme/jobs/1"),   # same link
        ("A2", "Gamma Inc", "https://gamma.com/2"),
        ("A3", "Gamma", "https://gamma.com/3?ref=x"),                     # same company+title+place
        ("B1", "Beta", "https://beta.com/1"),
    ]
    for job_id, company, url in rows:
        title = "Data Scientist" if job_id != "B1" else "ML Engineer"
        db.add(Job(job_id=job_id, job_title=title, location="New York, NY", job_url=url,
                   company=company, date_posted=today, first_seen=now, is_active=True))
    db.commit()
    params = dict(hours=72, family=None, company=None, search=None, since=None, sort="posted",
                  location_scope="any", sponsorship="any", level=None, limit=500, offset=0)
    out = get_latest_jobs(db=db, **params)
    assert out["total"] == 3
    assert sorted(j["job_id"] for j in out["jobs"]) in (["A1", "A2", "B1"], ["A2", "B1", "gh-1"],
                                                       ["A1", "A3", "B1"], ["A3", "B1", "gh-1"])
