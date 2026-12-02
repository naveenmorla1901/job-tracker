"""Brilliant Earth jobs from its JazzHR board."""
from app.scrapers.ats_boards import fetch_jazzhr_jobs


def get_brilliantearth_jobs(roles, days=7):
    """Return Brilliant Earth jobs posted in the last `days` days, grouped by role."""
    return fetch_jazzhr_jobs("brilliantearth", roles, days)
