"""Bechtel jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_bechtel_jobs(roles, days=7):
    """Return Bechtel jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://jobs.bechtel.com", roles, days)
