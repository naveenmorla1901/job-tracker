"""Siemens jobs from its Avature careers site."""
from app.scrapers.ats_boards import fetch_avature_jobs


def get_siemens_jobs(roles, days=7):
    """Return Siemens jobs posted in the last `days` days, grouped by role."""
    return fetch_avature_jobs("https://jobs.siemens.com/en_US/externaljobs/SearchJobs", roles, days)
