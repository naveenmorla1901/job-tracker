"""Tutor Intelligence jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_tutorintelligence_jobs(roles, days=7):
    """Return Tutor Intelligence jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("tutor-intelligence", roles, days)
