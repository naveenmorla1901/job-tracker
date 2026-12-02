"""BASF jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_basf_jobs(roles, days=7):
    """Return BASF jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://basf.jobs/search", roles, days)
