"""Doosan jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_doosan_jobs(roles, days=7):
    """Return Doosan jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.doosan.com/search/?createNewAlert=false&q=&locationsearch=", roles, days)
