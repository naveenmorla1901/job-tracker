"""Assa Abloy jobs from its SuccessFactors / jobs2web board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_assaabloy_jobs(roles, days=7):
    """Return Assa Abloy jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://assaabloy.jobs2web.com/search/",
        roles,
        days,
    )
