"""ProSidian Consulting jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_prosidianconsulting_jobs(roles, days=7):
    """Return ProSidian Consulting jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("prosidianconsulting", roles, days)
