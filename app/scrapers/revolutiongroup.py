"""Revolution Group jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_revolutiongroup_jobs(roles, days=7):
    """Return Revolution Group jobs posted in the last `days` days."""
    return fetch_workable_jobs("revolution-group", roles, days)
