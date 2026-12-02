"""Qualcomm jobs from its Eightfold board."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_qualcomm_jobs(roles, days=7):
    """Return Qualcomm jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs(
        "https://careers.qualcomm.com", "qualcomm.com", roles, days
    )
