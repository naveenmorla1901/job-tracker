"""Cambridge Mobile Telematics jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_cambridgemobiletelematics_jobs(roles, days=7):
    """Return Cambridge Mobile Telematics jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("cmt", roles, days)
