"""James Hardie jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_jameshardie_jobs(roles, days=7):
    """Return James Hardie jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.jameshardie.com/search/", roles, days)
