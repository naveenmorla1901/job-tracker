"""Pomelo Care jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_pomelocare_jobs(roles, days=7):
    """Return Pomelo Care jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("pomelo-care", roles, days)
