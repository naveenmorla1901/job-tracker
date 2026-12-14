"""Romanoff Group of Companies jobs from its Paylocity job board."""
from app.scrapers.ats_boards import fetch_paylocity_jobs


def get_romanoffgroupofcompanies_jobs(roles, days=7):
    """Return Romanoff Group of Companies jobs posted in the last `days` days, grouped by role."""
    return fetch_paylocity_jobs(
        "fab260e2-d9eb-4605-a361-24f25afb9ffe/Romanoff-Group-of-Companies",
        roles,
        days,
    )
