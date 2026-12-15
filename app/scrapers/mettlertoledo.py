"""Mettler-Toledo jobs from its Avature careers site."""
from app.scrapers.ats_boards import fetch_avature_jobs


def get_mettlertoledo_jobs(roles, days=7):
    """Return Mettler-Toledo jobs posted in the last `days` days, grouped by role."""
    return fetch_avature_jobs("https://careers.mt.com/en_US/careers/SearchJobs", roles, days)
