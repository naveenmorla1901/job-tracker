"""Robots and Pencils jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_robotsandpencils_jobs(roles, days=7):
    """Return Robots and Pencils jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("robotsandpencils", roles, days)
