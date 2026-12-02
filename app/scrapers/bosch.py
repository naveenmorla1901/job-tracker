"""Bosch jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_bosch_jobs(roles, days=7):
    """Return Bosch jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("BoschGroup", roles, days)
