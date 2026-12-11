"""Tests for how a scraper run updates the stored jobs."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Job
from app.scheduler import jobs as scheduler_jobs


@pytest.fixture
def db(tmp_path):
    engine = create_engine("sqlite:///{}".format(tmp_path / "runs.db"))
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def record(db, monkeypatch, jobs_by_role, error_lines=(), unavailable=None):
    monkeypatch.setattr(scheduler_jobs, "get_db", lambda: iter([db]))
    return scheduler_jobs.record_scraper_result(
        {
            "scraper_name": "abbott",
            "jobs_data": jobs_by_role,
            "error_lines": list(error_lines),
            "unavailable": unavailable,
            "crash": None,
            "start_time": datetime.now(timezone.utc),
            "end_time": datetime.now(timezone.utc),
        }
    )


def job(job_id, title="Engineer"):
    return {
        "job_id": job_id,
        "job_title": title,
        "job_url": "https://abbott.wd5.myworkdayjobs.com/en-US/abbottcareers/job/{}".format(job_id),
        "location": "United States",
        "date_posted": "2026-12-10",
        "employment_type": "Full time",
        "description": "Build things",
    }


def add_existing(db, job_id):
    db.add(
        Job(
            job_id=job_id,
            job_title="Existing",
            company="Abbott",
            job_url="https://abbott.wd5.myworkdayjobs.com/en-US/abbottcareers/job/{}".format(job_id),
            location="United States",
            date_posted=datetime(2026, 12, 9),
            is_active=True,
        )
    )
    db.commit()


def active_ids(db):
    db.expire_all()
    return {
        row.job_id
        for row in db.query(Job).filter(Job.company == "Abbott", Job.is_active.is_(True))
    }


def test_partial_run_keeps_unseen_jobs_active(db, monkeypatch):
    add_existing(db, "OLD")

    record(db, monkeypatch, {"Data Scientist": [job("NEW")]}, error_lines=["Error fetching X: 429"])

    # The 429 means this run never saw the rest of the board; OLD must stay
    # active so a throttled cycle cannot wipe the company's listings.
    assert active_ids(db) == {"OLD", "NEW"}


def test_failed_run_with_no_jobs_changes_nothing(db, monkeypatch):
    add_existing(db, "OLD")

    record(db, monkeypatch, {}, error_lines=["Error fetching X: 429"])

    assert active_ids(db) == {"OLD"}


def test_clean_run_marks_missing_jobs_inactive(db, monkeypatch):
    add_existing(db, "OLD")

    record(db, monkeypatch, {"Data Scientist": [job("NEW")]})

    assert active_ids(db) == {"NEW"}


def test_unavailable_board_keeps_stored_jobs(db, monkeypatch):
    add_existing(db, "OLD")

    record(
        db,
        monkeypatch,
        {"Data Scientist": [job("NEW")]},
        unavailable="board retired",
    )

    assert active_ids(db) == {"OLD", "NEW"}
