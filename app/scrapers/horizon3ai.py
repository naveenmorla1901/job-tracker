"""Horizon3.ai jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_horizon3ai_jobs(roles, days=7):
    """Return Horizon3.ai jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("horizon3ai", roles, days)
