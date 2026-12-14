"""Speechify jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_speechify_jobs(roles, days=7):
    """Return Speechify jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("speechify", roles, days)
