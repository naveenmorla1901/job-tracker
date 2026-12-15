"""Veeva Systems jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_veeva_jobs(roles, days=7):
    """Return Veeva Systems jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("veeva", roles, days)
