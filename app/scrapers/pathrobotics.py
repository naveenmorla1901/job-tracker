"""Path Robotics jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_pathrobotics_jobs(roles, days=7):
    """Return Path Robotics jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("pathrobotics", roles, days)
