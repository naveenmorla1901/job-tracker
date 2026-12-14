"""HumanSignal jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_humansignal_jobs(roles, days=7):
    """Return HumanSignal jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("humansignal", roles, days)
