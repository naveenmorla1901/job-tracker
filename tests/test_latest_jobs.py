"""Newest-first job view: /jobs/latest, the sort option, role families."""
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.endpoints.jobs import get_ai_ds_jobs, get_jobs, get_latest_jobs, posted_cutoff
from app.db.models import Base, Job
from app.role_families import classify_family
from dashboard_components.latest_jobs_page import build_params
from dashboard_components.utils import format_posted_date

NOW = datetime.utcnow()
TODAY = datetime(NOW.year, NOW.month, NOW.day)


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _job(job_id, title="Machine Learning Engineer", posted_days=0, seen_hours=1, **extra):
    values = dict(
        job_id=job_id,
        job_title=title,
        location="New York, NY",
        job_url=f"https://example.com/{job_id}",
        company="Acme",
        date_posted=TODAY - timedelta(days=posted_days),
        employment_type="Full-time",
        description="Python",
        first_seen=NOW - timedelta(hours=seen_hours),
        is_active=True,
    )
    values.update(extra)
    return Job(**values)


def _latest(db, **kwargs):
    params = dict(hours=72, family=None, company=None, search=None, since=None,
                  sort="posted", location_scope="any", sponsorship="any", level=None,
                  limit=500, offset=0)
    params.update(kwargs)
    return get_latest_jobs(db=db, **params)


@pytest.mark.parametrize("title,expected", [
    ("Senior Data Scientist", ["Data Science"]),
    ("Machine Learning Engineer", ["Machine Learning"]),
    ("AI Engineer", ["AI Engineer"]),
    ("Staff MLOps Engineer", ["MLOps"]),
    ("ML Platform Engineer", ["Machine Learning", "MLOps"]),
    ("Generative AI Engineer, LLM", ["AI Engineer", "LLM / GenAI"]),
    ("Analytics Engineer", ["Data / Analytics"]),
    ("AI Sales Account Executive", []),
    ("Construction Engineer", []),
])
def test_classify_family(title, expected):
    assert classify_family(title) == expected


def test_latest_sorts_by_posted_date_and_ignores_non_target_titles():
    db = _session()
    db.add_all([
        _job("old", posted_days=2, seen_hours=1),          # seen most recently, posted earliest
        _job("new", posted_days=0, seen_hours=30),
        _job("mid", "Data Scientist", posted_days=1, seen_hours=10),
        _job("pm", "Product Manager", posted_days=0),
        _job("analyst", "Data Analyst", posted_days=0),     # Data / Analytics: not a default family
        _job("stale", posted_days=10),
        _job("closed", posted_days=0, is_active=False),
    ])
    db.commit()

    response = _latest(db)
    assert [j["job_id"] for j in response["jobs"]] == ["new", "mid", "old"]
    assert response["total"] == 3
    assert response["family_counts"]["Machine Learning"] == 2
    assert response["jobs"][0]["families"] == ["Machine Learning"]

    by_seen = _latest(db, sort="first_seen")
    assert [j["job_id"] for j in by_seen["jobs"]] == ["old", "mid", "new"]

    with_analytics = _latest(db, family=["Data / Analytics"])
    assert [j["job_id"] for j in with_analytics["jobs"]] == ["analyst"]


def test_latest_hours_window_keeps_date_only_postings_from_the_window_start_day():
    db = _session()
    db.add_all([_job("today"), _job("yesterday", posted_days=1), _job("three", posted_days=3)])
    db.commit()
    ids = {j["job_id"] for j in _latest(db, hours=24)["jobs"]}
    # A board date of yesterday may be only a few hours old, so 24h keeps it.
    assert ids == {"today", "yesterday"}


def test_posted_cutoff_is_start_of_window_day():
    now = datetime(2026, 12, 11, 15, 30)
    assert posted_cutoff(24, now) == datetime(2026, 12, 10)
    assert posted_cutoff(3, now) == datetime(2026, 12, 11)


def test_latest_since_returns_only_jobs_first_seen_after_last_visit():
    db = _session()
    db.add_all([_job("before", seen_hours=5), _job("after", seen_hours=1)])
    db.commit()
    response = _latest(db, since=NOW - timedelta(hours=2))
    assert [j["job_id"] for j in response["jobs"]] == ["after"]


def test_latest_company_location_and_validation():
    db = _session()
    db.add_all([
        _job("us"),
        _job("paris", location="Paris, France"),
        _job("other", company="Globex"),
    ])
    db.commit()
    assert {j["job_id"] for j in _latest(db, location_scope="us")["jobs"]} == {"us", "other"}
    assert [j["job_id"] for j in _latest(db, company=["Globex"])["jobs"]] == ["other"]
    with pytest.raises(HTTPException):
        _latest(db, family=["Plumbing"])
    with pytest.raises(HTTPException):
        _latest(db, sort="score")


def test_jobs_and_ai_ds_accept_first_seen_sort():
    db = _session()
    db.add_all([
        _job("a", "Data Scientist", posted_days=0, seen_hours=20),
        _job("b", "Data Scientist", posted_days=1, seen_hours=1),
    ])
    db.commit()
    common = dict(company=None, search=None, location_scope="any", sponsorship="any", level=None)
    ai = get_ai_ds_jobs(db=db, days=7, category=None, sort="first_seen", **common)
    assert [j["job_id"] for j in ai["jobs"]] == ["b", "a"]
    ai = get_ai_ds_jobs(db=db, days=7, category=None, sort="posted", **common)
    assert [j["job_id"] for j in ai["jobs"]] == ["a", "b"]

    jobs = get_jobs(db=db, role=None, location=None, employment_type=None, days=None,
                    limit=100, offset=0, sort="first_seen", **common)
    assert [j["job_id"] for j in jobs["jobs"]] == ["b", "a"]


def test_dashboard_params_and_posted_label():
    since = datetime(2026, 12, 10, 8, 0, 0)
    params = build_params(72, ["Data Science", "MLOps"], "posted", ["Acme"], "nlp", since,
                          [("location_scope", "us_unclear")])
    assert params == [
        ("hours", 72), ("sort", "posted"),
        ("family", "Data Science"), ("family", "MLOps"),
        ("company", "Acme"), ("search", "nlp"),
        ("since", "2026-12-10T08:00:00"),
        ("location_scope", "us_unclear"),
    ]
    today = datetime(2026, 12, 11).date()
    assert format_posted_date("2026-12-11", today) == "Today · 2026-12-11"
    assert format_posted_date("2026-12-10", today) == "Yesterday · 2026-12-10"
    assert format_posted_date("2026-12-07", today) == "4d ago · 2026-12-07"
