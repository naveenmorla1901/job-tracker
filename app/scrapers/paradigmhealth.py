"""Paradigm Health (Deep Lens) jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_paradigmhealth_jobs(roles, days=7):
    """Return Paradigm Health jobs posted in the last `days` days."""
    return fetch_ashby_jobs("paradigm-health", roles, days)
