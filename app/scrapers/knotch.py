"""Knotch jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_knotch_jobs(roles, days=7):
    """Return Knotch jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("knotch-inc", roles, days)
