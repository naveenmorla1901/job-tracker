"""Norm Ai jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_normai_jobs(roles, days=7):
    """Return Norm Ai jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("norm", roles, days)
