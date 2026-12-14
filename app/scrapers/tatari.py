"""Tatari jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_tatari_jobs(roles, days=7):
    """Return Tatari jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("tatari", roles, days)
