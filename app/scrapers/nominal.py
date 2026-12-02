"""Nominal jobs from its Gem board."""
from app.scrapers.ats_boards import fetch_gem_jobs


def get_nominal_jobs(roles, days=7):
    """Return Nominal jobs posted in the last `days` days, grouped by role."""
    return fetch_gem_jobs("nominal", roles, days)
