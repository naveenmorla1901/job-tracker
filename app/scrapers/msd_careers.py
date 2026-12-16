"""Merck Sharp & Dohme jobs from its Phenom careers site.

The site lists the same postings as Merck Sharp & Dohme's Workday board and links each one
to it, so jobs are stored under their Workday ids and merge with the Workday
scraper's rows. It is reached without the Workday proxy pool.
"""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_msd_careers_jobs(roles, days=7):
    """Return Merck Sharp & Dohme jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://jobs.msd.com", roles, days, locale_path="/gb/en", workday_ids=True)
