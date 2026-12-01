"""Intelliguard jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_intelliguard_jobs(roles, days=7):
    """Return Intelliguard jobs posted in the last `days` days."""
    return fetch_rippling_jobs("intelliguard", roles, days)
