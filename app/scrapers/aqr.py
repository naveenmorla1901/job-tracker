"""AQR Capital Management jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_aqr_jobs(roles, days=7):
    """Return AQR Capital Management jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("aqr", roles, days)
