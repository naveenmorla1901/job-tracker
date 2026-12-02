"""Houghton Mifflin Harcourt jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_hmh_jobs(roles, days=7):
    """Return Houghton Mifflin Harcourt jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.hmhco.com/search/", roles, days)
