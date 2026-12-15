"""Arista Networks jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_aristanetworks_jobs(roles, days=7):
    """Return Arista Networks jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("aristanetworks", roles, days)
