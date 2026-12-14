"""Qlarant jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_qlarant_jobs(roles, days=7):
    """Return Qlarant jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "2feb901d-c93a-4cf0-af59-9e4a38814228",
        roles,
        days, cc_id="19000101_000001",
    )
