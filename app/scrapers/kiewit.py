"""Kiewit jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_kiewit_jobs(roles, days=7):
    """Return Kiewit jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://kiewitcareers.kiewit.com/Kiewit/search?locale=en_US", roles, days)
