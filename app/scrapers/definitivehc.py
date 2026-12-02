"""Definitive Healthcare jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_definitivehc_jobs(roles, days=7):
    """Return Definitive Healthcare jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("definitivehc", roles, days)
