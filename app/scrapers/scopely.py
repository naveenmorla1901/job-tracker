"""Scopely jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_scopely_jobs(roles, days=7):
    """Return Scopely jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("scopely", roles, days)
