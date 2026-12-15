"""Wipro jobs from its SuccessFactors careers site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_wipro_jobs(roles, days=7):
    """Return Wipro jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.wipro.com/search/?q=&locationsearch=", roles, days)
