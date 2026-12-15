"""Slalom jobs from its Avature careers site."""
from app.scrapers.ats_boards import fetch_avature_jobs


def get_slalom_jobs(roles, days=7):
    """Return Slalom jobs posted in the last `days` days, grouped by role."""
    return fetch_avature_jobs("https://jobs.slalom.com/en_US/careersmarketplace/SearchJobs", roles, days)
