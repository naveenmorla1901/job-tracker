"""Atomic jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_atomic_jobs(roles, days=7):
    """Return Atomic jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("atomic", roles, days)
