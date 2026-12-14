"""Quora jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_quora_jobs(roles, days=7):
    """Return Quora jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("quora", roles, days)
