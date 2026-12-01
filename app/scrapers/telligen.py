"""Telligen Tech jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_telligen_jobs(roles, days=7):
    """Return Telligen Tech jobs posted in the last `days` days."""
    return fetch_smartrecruiters_jobs("TelligentechInc", roles, days)
