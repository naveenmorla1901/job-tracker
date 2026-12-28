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
#    scraper and an importer) stored it under different ids. Only the same link,
#    or the same company, title, named place and posting day, counts as one
#    posting: a company can have several openings with one title in one city.
def test_latest_dedupe_key():
    from app.job_dedupe import dupe_keys

    day = datetime(2026, 12, 27)
    a = dupe_keys("https://boards.greenhouse.io/acme/jobs/1?gh_src=x", "Acme", "ML Engineer", "NYC", day)
    b = dupe_keys("https://job-boards.greenhouse.io/acme/jobs/1", "ACME", "Other", "NYC", day)
    c = dupe_keys("https://acme.com/careers/9", "acme, inc.", "ml engineer", "nyc", day)
    d = dupe_keys("https://acme.com/careers/10", "Acme", "ML Engineer", "NYC", day - timedelta(days=1))
    assert a[0] == b[0]                 # same link, other host spelling
    assert a[1] == c[1]                 # same company, title, place and day
    assert a[1] != d[1]                 # another day: another opening
    assert dupe_keys("", "Acme", "ML", "NYC", day)[0] is None
    for vague in ("N/A", "", "Remote", "United States", "3 Locations", None):
        assert dupe_keys("https://x.com/1", "Acme", "ML", vague, day)[1] is None


# Many sites put the job's own id in the link's query. An earlier version of
# url_key dropped the whole query, so every Hacker News post or every CoreWeave
# job had one link key, and all but one were hidden.
def test_link_key_keeps_job_ids_in_the_query():
    from app.job_dedupe import url_key

    hn = "https://news.ycombinator.com/item?id="
    assert url_key(hn + "46000001") != url_key(hn + "46000002")
    cw = "https://www.coreweave.com/careers/job?gh_jid="
    assert url_key(cw + "4001") != url_key(cw + "4002")
    adp = "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=abc&jobId="
    assert url_key(adp + "11") != url_key(adp + "12")
    # Tracking parameters and parameter order don't make a new link.
    assert url_key(cw + "4001&gh_src=abc&utm_source=li") == url_key(cw + "4001")
    assert url_key(adp + "11&lang=en_US") == url_key(
        "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?lang=en_US&jobId=11&cid=abc")
    assert url_key("https://jobs.lever.co/acme/1?lever-source=x&ref=y") == url_key("https://jobs.lever.co/acme/1/")


def test_collector_keeps_hn_posts_apart():
    from app import discovery_feed as d

    def hn(item, company):
        return d.Candidate(company, {"job_url": f"https://news.ycombinator.com/item?id={item}",
                                     "job_title": "ML Engineer", "location": ""}, {})

    first, second = hn(1, "Acme"), hn(2, "Beta")
    assert d.dedupe_candidates([first, second]) == [first, second]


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
        ("A1", "Acme", "https://boards.greenhouse.io/acme/jobs/1", "New York, NY", today),
        ("gh-1", "Acme", "https://job-boards.greenhouse.io/acme/jobs/1", "New York, NY", today),  # same link
        ("A2", "Gamma Inc", "https://gamma.com/2", "New York, NY", today),
        ("A3", "Gamma", "https://gamma.com/3?ref=x", "New York, NY", today),       # same posting
        ("A4", "Gamma", "https://gamma.com/4", "New York, NY", today - timedelta(days=1)),  # another day
        ("N1", "Delta", "https://delta.com/1", "N/A", today),
        ("N2", "Delta", "https://delta.com/2", "N/A", today),                     # place unknown: kept
    ]
    for job_id, company, url, place, posted in rows:
        db.add(Job(job_id=job_id, job_title="Data Scientist", location=place, job_url=url,
                   company=company, date_posted=posted, first_seen=now, is_active=True))
    db.commit()
    params = dict(hours=72, family=None, company=None, search=None, since=None, sort="posted",
                  location_scope="any", sponsorship="any", level=None, limit=500, offset=0)
    ids = {j["job_id"] for j in get_latest_jobs(db=db, **params)["jobs"]}
    assert len(ids) == 5
    assert len(ids & {"A1", "gh-1"}) == 1 and len(ids & {"A2", "A3"}) == 1
    assert {"A4", "N1", "N2"} <= ids
