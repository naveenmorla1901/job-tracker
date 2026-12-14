"""Strata Decision Technology jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_stratadecisiontechnology_jobs(roles, days=7):
    """Return Strata Decision Technology jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("stratacareers", roles, days)
