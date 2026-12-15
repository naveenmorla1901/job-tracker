"""City of New York jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_cityofnewyork_jobs(roles, days=7):
    """Return City of New York jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("cityofnewyork", roles, days)
