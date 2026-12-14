"""Humble Robotics jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_humblerobotics_jobs(roles, days=7):
    """Return Humble Robotics jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("humble-robotics", roles, days)
