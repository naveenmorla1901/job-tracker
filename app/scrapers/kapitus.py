"""Kapitus jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_kapitus_jobs(roles, days=7):
    """Return Kapitus jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("kapitus", roles, days)
