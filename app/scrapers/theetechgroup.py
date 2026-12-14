"""The E Tech Group jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_theetechgroup_jobs(roles, days=7):
    """Return The E Tech Group jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("etechgroup", roles, days)
