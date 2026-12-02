"""Babel Street jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_babelstreet_jobs(roles, days=7):
    """Return Babel Street jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("babelstreet", roles, days)
