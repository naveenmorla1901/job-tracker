"""Crane Group / Crane Plastics jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_cranegroupcraneplastics_jobs(roles, days=7):
    """Return Crane Group / Crane Plastics jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "92bb3c10-a886-4ab7-a3f5-3bcc40188e49",
        roles,
        days, cc_id="19000101_000001",
    )
