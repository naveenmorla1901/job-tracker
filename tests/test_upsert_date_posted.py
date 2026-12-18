"""upsert_job must not reset an existing job's posted date to "now".

Before this fix, any date_posted that wasn't exactly YYYY-MM-DD (or was
missing) was stored as the current time on every scrape, so old postings
kept showing as just posted. Uses an in-memory SQLite database and the
update path, which is plain SQLAlchemy (the insert path is Postgres-only).
"""
from datetime import datetime

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.crud import get_or_create_role, upsert_job
from app.db.models import Base, Job

FIRST_SEEN = datetime(2026, 11, 1, 8, 0)
STORED_POSTED = datetime(2026, 10, 30)


def _session_with_job():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Job(
        job_id="R100", job_title="Data Scientist", location="Columbus, OH",
        job_url="https://example.com/R100", company="Acme",
        date_posted=STORED_POSTED, employment_type="Full-time",
        description="Python", first_seen=FIRST_SEEN, last_updated=FIRST_SEEN,
        is_active=True,
    ))
    db.commit()
    return db


def _scrape(date_posted):
    return {
        "job_id": "R100", "job_title": "Data Scientist", "location": "Columbus, OH",
        "job_url": "https://example.com/R100", "employment_type": "Full-time",
        "description": "Python", "date_posted": date_posted,
    }


@pytest.mark.parametrize("value", [None, "", "N/A", "Posted 3 days ago"])
def test_missing_or_unreadable_date_keeps_stored_date(value):
    db = _session_with_job()
    role = get_or_create_role(db, "Data Scientist")
    is_new, job, _ = upsert_job(db, _scrape(value), "Acme", role)
    assert is_new is False
    db.refresh(job)
    assert job.date_posted == STORED_POSTED
    assert job.first_seen == FIRST_SEEN


def test_readable_date_in_another_format_updates_stored_date():
    db = _session_with_job()
    role = get_or_create_role(db, "Data Scientist")
    _, job, _ = upsert_job(db, _scrape("2026-12-05T10:00:00Z"), "Acme", role)
    db.refresh(job)
    assert job.date_posted == datetime(2026, 12, 5)

    # A later scrape without a date leaves that readable date alone.
    _, job, _ = upsert_job(db, _scrape("N/A"), "Acme", role)
    db.refresh(job)
    assert job.date_posted == datetime(2026, 12, 5)
