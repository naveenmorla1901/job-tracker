"""84.51° jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_8451_jobs(roles, days=7):
    """Return 84.51° jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("8451", roles, days)
