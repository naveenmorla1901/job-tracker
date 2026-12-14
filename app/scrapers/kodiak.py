"""Kodiak jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_kodiak_jobs(roles, days=7):
    """Return Kodiak jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("kodiak", roles, days)
