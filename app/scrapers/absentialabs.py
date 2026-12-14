"""Absentia Labs jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_absentialabs_jobs(roles, days=7):
    """Return Absentia Labs jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("absentia-labs", roles, days)
