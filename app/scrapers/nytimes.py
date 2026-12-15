"""The New York Times jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_nytimes_jobs(roles, days=7):
    """Return The New York Times jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("thenewyorktimes", roles, days)
