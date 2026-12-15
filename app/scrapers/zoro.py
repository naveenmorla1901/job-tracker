"""Zoro jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_zoro_jobs(roles, days=7):
    """Return Zoro jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("zoro", roles, days)
