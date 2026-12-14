"""Starbucks jobs from its Eightfold career site."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_starbucks_jobs(roles, days=7):
    """Return Starbucks jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://starbucks.eightfold.ai", "starbucks.com", roles, days)
