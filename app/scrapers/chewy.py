"""Chewy jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_chewy_jobs(roles, days=7):
    """Return Chewy jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.chewy.com", roles, days, locale_path="/us/en")
