"""The Wonderful Company jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_wonderfulcompany_jobs(roles, days=7):
    """Return The Wonderful Company jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("TheWonderfulCompany", roles, days)
