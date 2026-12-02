"""Foley jobs from its Eightfold board."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_foley_jobs(roles, days=7):
    """Return Foley jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://foleyeq.eightfold.ai", "foleyeq.com", roles, days)
