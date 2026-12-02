"""Duolingo jobs from its Breezy board."""
from app.scrapers.ats_boards import fetch_breezy_jobs


def get_duolingo_jobs(roles, days=7):
    """Return Duolingo jobs posted in the last `days` days, grouped by role."""
    return fetch_breezy_jobs("duolingo", roles, days)
