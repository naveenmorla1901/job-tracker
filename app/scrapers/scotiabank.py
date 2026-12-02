"""Scotiabank jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_scotiabank_jobs(roles, days=7):
    """Return Scotiabank jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.scotiabank.com/search/", roles, days)
