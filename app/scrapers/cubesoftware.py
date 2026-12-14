"""Cube Software jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_cubesoftware_jobs(roles, days=7):
    """Return Cube Software jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("cubesoftware", roles, days)
