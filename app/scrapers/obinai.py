"""Obin AI jobs from its Gem board."""
from app.scrapers.ats_boards import fetch_gem_jobs


def get_obinai_jobs(roles, days=7):
    """Return Obin AI jobs posted in the last `days` days, grouped by role."""
    return fetch_gem_jobs("obin-ai", roles, days)
