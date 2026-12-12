"""IFS jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_ifs_jobs(roles, days=7):
    """Return IFS jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("IFS1", roles, days)
