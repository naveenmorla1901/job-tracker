"""Cornerstone jobs from its Cornerstone job board."""
from app.scrapers.ats_boards import fetch_cornerstone_jobs


def get_cornerstone_jobs(roles, days=7):
    """Return Cornerstone jobs posted in the last `days` days, grouped by role."""
    return fetch_cornerstone_jobs("cornerstone", roles, days, career_site_id=2)
