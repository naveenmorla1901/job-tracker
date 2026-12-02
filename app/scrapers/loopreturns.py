"""Loop Returns jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_loopreturns_jobs(roles, days=7):
    """Return Loop Returns jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("loopreturns", roles, days)
