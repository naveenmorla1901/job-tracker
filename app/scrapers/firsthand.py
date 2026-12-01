"""firsthand jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_firsthand_jobs(roles, days=7):
    """Return firsthand jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("firsthand", roles, days)
