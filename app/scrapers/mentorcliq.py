"""MentorcliQ jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_mentorcliq_jobs(roles, days=7):
    """Return MentorcliQ jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("mentorcliq", roles, days)
