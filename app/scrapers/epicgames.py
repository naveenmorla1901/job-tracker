"""Epic Games jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_epicgames_jobs(roles, days=7):
    """Return Epic Games jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("epicgames", roles, days)
