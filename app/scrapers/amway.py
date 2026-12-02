"""Amway jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_amway_jobs(roles, days=7):
    """Return Amway jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.amway.com/search/?q=&locationsearch=&optionsFacetsDD_country=", roles, days)
