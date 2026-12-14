"""Enzo Tech Group jobs from its Teamtailor board."""
from app.scrapers.ats_boards import fetch_teamtailor_jobs


def get_enzotechgroup_jobs(roles, days=7):
    """Return Enzo Tech Group jobs posted in the last `days` days, grouped by role."""
    return fetch_teamtailor_jobs("enzo.teamtailor.com", roles, days)
