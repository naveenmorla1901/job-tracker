"""Dominion Energy jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_dominionenergy_jobs(roles, days=7):
    """Return Dominion Energy jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.dominionenergy.com/search/?q=&locationsearch=", roles, days)
