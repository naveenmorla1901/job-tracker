"""Mytra jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_mytra_jobs(roles, days=7):
    """Return Mytra jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("mytra", roles, days)
