"""Flashpoint jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_flashpoint_jobs(roles, days=7):
    """Return Flashpoint jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("flashpoint.io", roles, days)
