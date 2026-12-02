"""Swish Analytics jobs from its TeamTailor board."""
from app.scrapers.ats_boards import fetch_teamtailor_jobs


def get_swishanalytics_jobs(roles, days=7):
    """Return Swish Analytics jobs posted in the last `days` days, grouped by role."""
    return fetch_teamtailor_jobs("swishanalytics.na.teamtailor.com", roles, days)
