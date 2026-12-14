"""Graham Capital Management jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_grahamcapitalmanagementlp_jobs(roles, days=7):
    """Return Graham Capital Management jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("grahamcapitalmanagement", roles, days)
