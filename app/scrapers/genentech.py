"""Genentech jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_genentech_jobs(roles, days=7):
    """Return Genentech jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.gene.com", roles, days)
