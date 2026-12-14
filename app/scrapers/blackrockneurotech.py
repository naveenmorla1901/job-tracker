"""Blackrock Neurotech jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_blackrockneurotech_jobs(roles, days=7):
    """Return Blackrock Neurotech jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("blackrockneurotech", roles, days)
