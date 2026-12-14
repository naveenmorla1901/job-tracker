"""Collinear AI jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_collinearai_jobs(roles, days=7):
    """Return Collinear AI jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("collinear-ai", roles, days)
