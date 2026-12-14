"""Podium jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_podium_jobs(roles, days=7):
    """Return Podium jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("podium81", roles, days)
