"""Western Digital jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_westerndigital_jobs(roles, days=7):
    """Return Western Digital jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("WesternDigital", roles, days)
