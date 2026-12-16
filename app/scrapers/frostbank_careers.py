"""Frost Bank jobs from its Phenom careers site.

The site lists the same postings as Frost Bank's Workday board and links each one
to it, so jobs are stored under their Workday ids and merge with the Workday
scraper's rows. It is reached without the Workday proxy pool.
"""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_frostbank_careers_jobs(roles, days=7):
    """Return Frost Bank jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.frostbank.com", roles, days, locale_path="/us/en", workday_ids=True)
