"""Irth Solutions jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_irthsolutions_jobs(roles, days=7):
    """Return Irth Solutions jobs posted in the last `days` days."""
    return fetch_workable_jobs("irth-solutions", roles, days)
