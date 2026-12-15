"""Jane Street jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_janestreet_jobs(roles, days=7):
    """Return Jane Street jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("janestreet", roles, days)
