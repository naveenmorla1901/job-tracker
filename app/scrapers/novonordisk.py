"""Novo Nordisk jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_novonordisk_jobs(roles, days=7):
    """Return Novo Nordisk jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.novonordisk.com/search/",
        roles,
        days,
    )
