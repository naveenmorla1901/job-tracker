"""Cerebras Systems jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_cerebrassystems_jobs(roles, days=7):
    """Return Cerebras Systems jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("cerebras", roles, days)
