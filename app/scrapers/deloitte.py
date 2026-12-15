"""Deloitte US jobs from its Avature careers site."""
from app.scrapers.ats_boards import fetch_avature_jobs


def get_deloitte_jobs(roles, days=7):
    """Return Deloitte jobs posted in the last `days` days, grouped by role."""
    return fetch_avature_jobs("https://apply.deloitte.com/en_US/careers/SearchJobs", roles, days)
