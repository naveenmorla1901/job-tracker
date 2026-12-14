"""Sony Interactive Entertainment jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_sonyinteractiveentertainment_jobs(roles, days=7):
    """Return Sony Interactive Entertainment jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("siei", roles, days)
