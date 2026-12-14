"""Simple Staffing jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_simplestaffing_jobs(roles, days=7):
    """Return Simple Staffing jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("simple-staffing", roles, days)
