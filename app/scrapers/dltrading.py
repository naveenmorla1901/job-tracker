"""DL Trading jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_dltrading_jobs(roles, days=7):
    """Return DL Trading jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("confidentialsportstradingfirm", roles, days)
