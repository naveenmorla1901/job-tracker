"""Seamless.AI jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_seamlessai_jobs(roles, days=7):
    """Return Seamless.AI jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("seamless", roles, days)
