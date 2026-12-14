"""Gotion jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_gotion_jobs(roles, days=7):
    """Return Gotion jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("gotion", roles, days)
