"""Raising Cane's jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_raisingcanes_jobs(roles, days=7):
    """Return Raising Cane's jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("RaisingCanes", roles, days)
