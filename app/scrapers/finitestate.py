"""Finite State jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_finitestate_jobs(roles, days=7):
    """Return Finite State jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("finitestate", roles, days)
