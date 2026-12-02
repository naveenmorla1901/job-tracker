"""Meeru AI Inc jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_meeruai_jobs(roles, days=7):
    """Return Meeru AI Inc jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("meeru-ai-inc", roles, days)
