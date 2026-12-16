"""Bristol Myers Squibb jobs from its Eightfold careers site.

Eightfold mirrors Bristol Myers Squibb's Workday board and reports each posting's Workday
requisition id, so rows merge with the Workday scraper's. It is reached without
the Workday proxy pool.
"""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_bms_careers_jobs(roles, days=7):
    """Return Bristol Myers Squibb jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://jobs.bms.com", "bms.com", roles, days)
