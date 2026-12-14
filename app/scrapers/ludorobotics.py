"""Ludo Robotics jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_ludorobotics_jobs(roles, days=7):
    """Return Ludo Robotics jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("ludorobotics", roles, days)
