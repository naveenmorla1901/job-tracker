"""M/I Homes jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_mihomes_jobs(roles, days=7):
    """Return M/I Homes jobs posted in the last `days` days."""
    return fetch_workable_jobs("mi-homes", roles, days)
