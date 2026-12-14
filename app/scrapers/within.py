"""WITHIN jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_within_jobs(roles, days=7):
    """Return WITHIN jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("agencywithin", roles, days)
