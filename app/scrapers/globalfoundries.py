"""GlobalFoundries jobs from its Eightfold board."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_globalfoundries_jobs(roles, days=7):
    """Return GlobalFoundries jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://careers.gf.com", "globalfoundries.com", roles, days)
