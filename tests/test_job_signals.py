"""Tests for keyword location / sponsorship / level tagging and the API filters."""
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.endpoints.jobs import get_ai_ds_jobs, get_jobs, get_matching_jobs
from app.db.models import Base, Job
from app.job_signals import (
    NON_US,
    UNCLEAR,
    US,
    classify_level,
    classify_location,
    detect_sponsorship,
)
from app.role_categories import classify_title


# Real location strings seen on the deployed dashboard.
@pytest.mark.parametrize(
    "location",
    [
        "Palo Alto, CA",
        "US, CA, Santa Clara",
        "Palo Alto, CA, US, 94304",
        "Spring, TX, US, 77389",
        "South San Francisco, California, United States of America",
        "Wilmington, DE",
        "FL-Tampa",
        "Remote-FL",
        "Atlanta GA",
        "Seattle (WA)",
        "Remote, United States",
        "US - Remote (Any location)",
        "Hub - San Francisco",
        "GEORGIA - VIRTUAL - GA01",
        "(USA) ISD Office - DGTC AR BENTONVILLE Home Office",
        "San Francisco, California; Toronto, Canada",
    ],
)
def test_us_locations(location):
    assert classify_location(location) == US


@pytest.mark.parametrize(
    "location",
    [
        "Bangalore, KA, IN, 560066",          # IN is India here, not Indiana
        "Garching bei München (Munich), DE, 85748",  # DE is Germany, not Delaware
        "Toronto, ON, CAN",
        "Vancouver, British Columbia, CAN",
        "Remote, Ontario",
        "Remote - United Kingdom",
        "IND - Telangana - Hyderabad (Hitec City Raidurg)",
        "1401-G-India: Floor 1 to 12, Hafeezpet Phoenix, Hyderabad",
        "Curitiba, PR, BR, 80420-080",
        "Singapore, SG, 117440",
        "London",
        "GBS Chennai",
        "Heredia, Heredia, CRI",
        "Remote, REMOTE, India",
    ],
)
def test_non_us_locations(location):
    assert classify_location(location) == NON_US


@pytest.mark.parametrize(
    "location", ["2 Locations", "44 Locations", "Remote", "Hybrid", "N/A", "", None]
)
def test_unclear_locations(location):
    assert classify_location(location) == UNCLEAR


@pytest.mark.parametrize(
    "text",
    [
        "Visa sponsorship is available for this position.",
        "We will sponsor H-1B visas for qualified candidates.",
        "This role is eligible for visa sponsorship.",
        "We support H-1B transfers and STEM OPT.",
    ],
)
def test_sponsorship_included(text):
    status, evidence = detect_sponsorship("About the role. " + text)
    assert status == "included"
    assert evidence


@pytest.mark.parametrize(
    "text",
    [
        "We are unable to sponsor visas for this role.",
        "Applicants must be authorized to work in the US without sponsorship.",
        "Visa sponsorship is not available.",
        "Candidates who now or in the future require sponsorship will not be considered.",
        "Must be a U.S. citizen.",
        "An active Secret clearance is required.",
        "This position does not offer immigration sponsorship.",
    ],
)
def test_sponsorship_ruled_out(text):
    status, _ = detect_sponsorship("About the role. " + text)
    assert status == "not_included"


@pytest.mark.parametrize(
    "text",
    [
        "",
        None,
        "Build ML pipelines in Python and SQL.",
        # The company Visa, not a visa.
        "Visa is a world leader in digital payments.",
    ],
)
def test_sponsorship_not_mentioned(text):
    assert detect_sponsorship(text) == ("not_mentioned", None)


def test_ruling_out_wins_over_offering():
    text = "We sponsor visas for some roles. This role cannot sponsor visas."
    assert detect_sponsorship(text)[0] == "not_included"


@pytest.mark.parametrize(
    "title,level",
    [
        ("Machine Learning Engineer", "Entry / Mid"),
        ("Data Scientist II", "Entry / Mid"),
        ("Senior Data Scientist", "Senior"),
        ("Sr. ML Engineer", "Senior"),
        ("Staff AI Engineer", "Lead / Staff"),
        ("Principal Data Architect", "Lead / Staff"),
        ("Director of Data Science", "Manager+"),
        ("Data Science Manager", "Manager+"),
        ("AI Engineering Intern", "Intern"),
    ],
)
def test_levels(title, level):
    assert classify_level(title) == level


@pytest.mark.parametrize(
    "title",
    [
        "Counsel, Tech, AI, and IP",
        "Privacy & AI Senior Counsel",
        "Senior AI AML Policy Specialist",
        "AI Trainer - Python",
        "Data Entry Specialist",
        "Data Center Technician, AI Infrastructure",
    ],
)
def test_non_technical_ai_titles_are_not_categorized(title):
    assert classify_title(title) == []


# -- API filters --------------------------------------------------------------
def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed(db):
    def job(job_id, title, location, description=""):
        return Job(
            job_id=job_id,
            job_title=title,
            location=location,
            job_url=f"https://example.com/{job_id}",
            company="Acme",
            date_posted=datetime.utcnow(),
            employment_type="Full-time",
            description=description,
            is_active=True,
        )

    db.add_all([
        job("US1", "Data Scientist", "Austin, TX",
            "Python SQL. Visa sponsorship is available."),
        job("US2", "Senior Data Scientist", "New York, NY",
            "Python SQL. We are unable to sponsor visas."),
        job("UN1", "Data Scientist", "3 Locations", "Python SQL."),
        job("IN1", "Data Scientist", "Bengaluru, Karnataka, India",
            "Python SQL. Visa sponsorship is available."),
    ])
    db.commit()


# Since e4e5ebd (Dec 2) the endpoints declare defaults as `= Query(default)`
# (Python 3.8 has no typing.Annotated). FastAPI fills those in for a request,
# but a direct call gets the Query object itself, which the filters reject
# with a 422. Called directly, every query parameter has to be passed.
FILTER_DEFAULTS = dict(location_scope="any", sponsorship="any", level=None, sort="posted")


def _ai_ds(db, **kwargs):
    params = dict(FILTER_DEFAULTS, days=7, category=None, company=None, search=None)
    params.update(kwargs)
    return get_ai_ds_jobs(db=db, **params)


def _ids(response):
    return sorted(job["job_id"] for job in response["jobs"])


def test_ai_ds_location_scopes():
    db = _session()
    _seed(db)
    assert _ids(_ai_ds(db)) == ["IN1", "UN1", "US1", "US2"]
    assert _ids(_ai_ds(db, location_scope="us")) == ["US1", "US2"]
    assert _ids(_ai_ds(db, location_scope="us_unclear")) == ["UN1", "US1", "US2"]
    db.close()


def test_ai_ds_sponsorship_and_level_filters():
    db = _session()
    _seed(db)
    assert _ids(_ai_ds(db, location_scope="us", sponsorship="included")) == ["US1"]
    assert _ids(_ai_ds(db, sponsorship="hide_ruled_out")) == ["IN1", "UN1", "US1"]
    assert _ids(_ai_ds(db, level=["Senior"])) == ["US2"]

    tagged = {job["job_id"]: job for job in _ai_ds(db)["jobs"]}
    assert tagged["US1"]["sponsorship_label"] == "Included"
    assert tagged["UN1"]["sponsorship"] == "not_mentioned"
    assert tagged["UN1"]["sponsorship_label"] == "Not included"
    assert tagged["UN1"]["region"] == "unclear"
    db.close()


def test_jobs_endpoint_filters_before_paginating():
    db = _session()
    _seed(db)
    response = get_jobs(
        db=db, role=None, company=None, location=None, employment_type=None,
        search=None, days=7, limit=1, offset=0,
        **dict(FILTER_DEFAULTS, location_scope="us"),
    )
    assert response["total"] == 2
    assert len(response["jobs"]) == 1
    assert response["jobs"][0]["region"] == "us"
    db.close()


def test_matches_strict_us_scope_drops_unclear_locations():
    db = _session()
    _seed(db)
    common = dict(
        db=db, days=7, min_score=0, us_only=True, include_excluded=False,
        company=None, category=None, search=None, limit=200, offset=0,
        sponsorship="any", level=None,
    )
    loose = _ids(get_matching_jobs(**common, location_scope=None))
    strict = _ids(get_matching_jobs(**common, location_scope="us"))
    assert "UN1" in loose and "IN1" not in loose
    assert "UN1" not in strict
    db.close()


def test_invalid_filter_values_are_rejected():
    from fastapi import HTTPException

    db = _session()
    with pytest.raises(HTTPException):
        _ai_ds(db, location_scope="mars")
    with pytest.raises(HTTPException):
        _ai_ds(db, sponsorship="maybe")
    with pytest.raises(HTTPException):
        _ai_ds(db, level=["CEO"])
    db.close()
