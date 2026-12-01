"""Upstart jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_upstart_jobs(roles, days=7):
    """Return Upstart jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("upstart", roles, days)
