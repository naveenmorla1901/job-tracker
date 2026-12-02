"""Bill.com jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_billcom_jobs(roles, days=7):
    """Return Bill.com jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("billcom", roles, days)
