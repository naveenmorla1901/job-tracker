"""Panelmatic jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_panelmatic_jobs(roles, days=7):
    """Return Panelmatic jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("panelmatic-inc", roles, days)
