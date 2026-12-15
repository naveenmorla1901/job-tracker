"""Trace3 jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_trace3_jobs(roles, days=7):
    """Return Trace3 jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("trace3", roles, days)
