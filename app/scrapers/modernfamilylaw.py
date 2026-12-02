"""Modern Family Law jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_modernfamilylaw_jobs(roles, days=7):
    """Return Modern Family Law jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("modern-family-law-1", roles, days)
