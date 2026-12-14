"""Vistage Worldwide jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_vistageworldwide_jobs(roles, days=7):
    """Return Vistage Worldwide jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs("373ac22f-7e8a-4645-8720-252603547d52", roles, days)
