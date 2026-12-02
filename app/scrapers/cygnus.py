"""Cygnus Professionals jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_cygnus_jobs(roles, days=7):
    """Return Cygnus Professionals jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("CygnusProfessionalsInc2", roles, days)
