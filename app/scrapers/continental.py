"""Continental jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_continental_jobs(roles, days=7):
    """Return Continental jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("continental", roles, days)
