"""John Snow Labs jobs from its SmartRecruiters board."""
from app.scrapers.ats_boards import fetch_smartrecruiters_jobs


def get_johnsnowlabs_jobs(roles, days=7):
    """Return John Snow Labs jobs posted in the last `days` days, grouped by role."""
    return fetch_smartrecruiters_jobs("JohnSnowLabs", roles, days)
