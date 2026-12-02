"""ALTEN Technology USA jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_altentechnologyusa_jobs(roles, days=7):
    """Return ALTEN Technology USA jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("altentechnologyusa", roles, days)
