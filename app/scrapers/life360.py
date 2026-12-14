"""Life360 jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_life360_jobs(roles, days=7):
    """Return Life360 jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("life360", roles, days)
