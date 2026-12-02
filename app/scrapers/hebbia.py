"""Hebbia jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_hebbia_jobs(roles, days=7):
    """Return Hebbia jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("hebbia-ai", roles, days)
