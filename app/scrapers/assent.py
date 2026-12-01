"""Assent jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_assent_jobs(roles, days=7):
    """Return Assent jobs posted in the last `days` days."""
    return fetch_smartrecruiters_jobs("Assent", roles, days)
