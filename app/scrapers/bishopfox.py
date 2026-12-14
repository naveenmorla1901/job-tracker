"""Bishop Fox jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_bishopfox_jobs(roles, days=7):
    """Return Bishop Fox jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("bishopfox", roles, days)
