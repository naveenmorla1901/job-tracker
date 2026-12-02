"""Hexion jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_hexion_jobs(roles, days=7):
    """Return Hexion jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.hexion.com/search/", roles, days)
