"""Fetch Rewards jobs from its Gem board."""
from app.scrapers.ats_boards import fetch_gem_jobs


def get_fetchrewards_jobs(roles, days=7):
    """Return Fetch Rewards jobs posted in the last `days` days, grouped by role."""
    return fetch_gem_jobs("fetch", roles, days)
