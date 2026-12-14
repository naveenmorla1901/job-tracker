"""Purdue University jobs from its SuccessFactors career site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_purdueuniversity_jobs(roles, days=7):
    """Return Purdue University jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.purdue.edu/search/?q=&locationsearch=&optionsFacetsDD_country=",
        roles,
        days,
    )
