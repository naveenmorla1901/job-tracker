"""Hi Marley jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_himarley_jobs(roles, days=7):
    """Return Hi Marley jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("himarley", roles, days)
