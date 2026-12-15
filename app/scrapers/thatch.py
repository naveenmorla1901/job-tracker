"""Thatch jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_thatch_jobs(roles, days=7):
    """Return Thatch jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("thatch", roles, days)
