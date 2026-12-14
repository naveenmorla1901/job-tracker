"""Enova jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_enova_jobs(roles, days=7):
    """Return Enova jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("enova", roles, days)
