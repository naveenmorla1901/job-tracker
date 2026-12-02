"""C3.ai jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_c3ai_jobs(roles, days=7):
    """Return C3.ai jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("c3ascend", roles, days)
