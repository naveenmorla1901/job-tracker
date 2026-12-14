"""Community Care of North Carolina jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_communitycareofnorthcarolina_jobs(roles, days=7):
    """Return Community Care of North Carolina jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "e19abba7-a8ad-4c26-948f-cf26888754a7",
        roles,
        days, cc_id="19000101_000001",
    )
