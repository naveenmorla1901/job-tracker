"""Laminar jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_laminar_jobs(roles, days=7):
    """Return Laminar jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("runlaminar", roles, days)
