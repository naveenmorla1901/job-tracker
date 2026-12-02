"""Insurance Institute for Business & Home Safety jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_ibhs_jobs(roles, days=7):
    """Return Insurance Institute for Business & Home Safety jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("ibhs", roles, days)
