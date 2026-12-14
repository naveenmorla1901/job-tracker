"""Komodo Health jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_komodohealth_jobs(roles, days=7):
    """Return Komodo Health jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("komodohealth", roles, days)
