"""Redi.Health jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_redihealth_jobs(roles, days=7):
    """Return Redi.Health jobs posted in the last `days` days."""
    return fetch_lever_jobs("redi.health", roles, days)
