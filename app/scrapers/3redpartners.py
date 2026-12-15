"""3Red Partners jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_3redpartners_jobs(roles, days=7):
    """Return 3Red Partners jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("3redpartners", roles, days)
