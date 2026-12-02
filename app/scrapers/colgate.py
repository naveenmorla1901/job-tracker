"""Colgate-Palmolive jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_colgate_jobs(roles, days=7):
    """Return Colgate-Palmolive jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.colgate.com/search/?q=&locationsearch=", roles, days)
