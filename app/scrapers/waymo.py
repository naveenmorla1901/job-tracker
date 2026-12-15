"""Waymo jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_waymo_jobs(roles, days=7):
    """Return Waymo jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("waymo", roles, days)
