"""Designed Conveyor Systems jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_designedconveyorsystems_jobs(roles, days=7):
    """Return Designed Conveyor Systems jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("designedconveyorsystems", roles, days)
