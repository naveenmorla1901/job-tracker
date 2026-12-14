"""Together AI jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_togetherai_jobs(roles, days=7):
    """Return Together AI jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("togetherai", roles, days)
