"""Extreme Networks jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_extremenetworks_jobs(roles, days=7):
    """Return Extreme Networks jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("extremenetworks", roles, days)
