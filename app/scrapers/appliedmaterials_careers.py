"""Applied Materials jobs from its Eightfold careers site.

Eightfold mirrors Applied Materials's Workday board and reports each posting's Workday
requisition id, so rows merge with the Workday scraper's. It is reached without
the Workday proxy pool.
"""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_appliedmaterials_careers_jobs(roles, days=7):
    """Return Applied Materials jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://careers.appliedmaterials.com", "appliedmaterials.com", roles, days)
