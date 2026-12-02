"""AndHealth jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_andhealth_jobs(roles, days=7):
    """Return AndHealth jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("andhealth", roles, days)
