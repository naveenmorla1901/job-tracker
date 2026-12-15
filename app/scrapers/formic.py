"""Formic jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_formic_jobs(roles, days=7):
    """Return Formic jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("formic", roles, days)
