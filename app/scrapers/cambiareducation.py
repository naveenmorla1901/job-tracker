"""Cambiar Education jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_cambiareducation_jobs(roles, days=7):
    """Return Cambiar Education jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("cambiareducation", roles, days)
