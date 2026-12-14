"""Jeni's Splendid Ice Creams jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_jenissplendidicecreams_jobs(roles, days=7):
    """Return Jeni's Splendid Ice Creams jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "0d307d2f-6072-4874-ba03-4654ef92882b",
        roles,
        days, cc_id="19000101_000001",
    )
