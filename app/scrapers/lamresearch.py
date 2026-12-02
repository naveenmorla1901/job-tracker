"""Lam Research jobs from its Eightfold board."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_lamresearch_jobs(roles, days=7):
    """Return Lam Research jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs(
        "https://careers.lamresearch.com", "lamresearch.com", roles, days
    )
