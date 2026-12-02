"""Puget Sound Energy jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_pse_jobs(roles, days=7):
    """Return Puget Sound Energy jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.pse.com/search", roles, days)
