"""Helion jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_helion_jobs(roles, days=7):
    """Return Helion jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("helion", roles, days)
