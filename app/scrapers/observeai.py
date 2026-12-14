"""Observe.AI jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_observeai_jobs(roles, days=7):
    """Return Observe.AI jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("observeai", roles, days)
