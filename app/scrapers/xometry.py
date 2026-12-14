"""Xometry jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_xometry_jobs(roles, days=7):
    """Return Xometry jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("xometry", roles, days)
