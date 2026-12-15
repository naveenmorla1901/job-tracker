"""Univar Solutions jobs from its SuccessFactors career site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_univar_jobs(roles, days=7):
    """Return Univar Solutions jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.univarsolutions.com/search/?q=&locationsearch=", roles, days)
