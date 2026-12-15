"""Vaco by Highspring jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_vaco_jobs(roles, days=7):
    """Return Vaco by Highspring jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("vacobyhighspring", roles, days)
