"""CDC Foundation jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_cdcfoundation_jobs(roles, days=7):
    """Return CDC Foundation jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "014dfa20-d261-4f83-8d77-5edb4e15f0f8",
        roles,
        days, cc_id="19000101_000001",
    )
