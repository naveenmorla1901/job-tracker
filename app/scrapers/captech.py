"""CapTech Consulting jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_captech_jobs(roles, days=7):
    """Return CapTech Consulting jobs posted in the last `days` days."""
    return fetch_smartrecruiters_jobs("CapTechConsulting", roles, days)
