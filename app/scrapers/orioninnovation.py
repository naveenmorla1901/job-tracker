"""Orion Innovation jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_orioninnovation_jobs(roles, days=7):
    """Return Orion Innovation jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("orioninnovation", roles, days)
