"""Berry Street jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_berrystreet_jobs(roles, days=7):
    """Return Berry Street jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("berry-street", roles, days)
