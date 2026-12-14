"""Skyworks Solutions jobs from its SuccessFactors career site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_skyworkssolutions_jobs(roles, days=7):
    """Return Skyworks Solutions jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.skyworksinc.com/search/?q=&locationsearch=&optionsFacetsDD_country=",
        roles,
        days,
    )
