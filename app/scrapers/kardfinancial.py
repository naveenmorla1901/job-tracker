"""Kard Financial jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_kardfinancial_jobs(roles, days=7):
    """Return Kard Financial jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("kardfinancialinc", roles, days)
