"""Virtu Financial jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_virtufinancial_jobs(roles, days=7):
    """Return Virtu Financial jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("virtu", roles, days)
