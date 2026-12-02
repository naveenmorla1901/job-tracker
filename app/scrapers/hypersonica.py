"""Hypersonica jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_hypersonica_jobs(roles, days=7):
    """Return Hypersonica jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("hypersonica-prod", roles, days)
