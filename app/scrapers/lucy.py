"""Lucy AI (Capacity) jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_lucy_jobs(roles, days=7):
    """Return Lucy AI jobs posted in the last `days` days."""
    return fetch_rippling_jobs("capacity", roles, days)
