"""Candid (Candid Care Co.) jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_candid_jobs(roles, days=7):
    """Return Candid jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("candid", roles, days)
