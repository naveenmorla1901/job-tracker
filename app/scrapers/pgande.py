"""PG&E jobs from its SuccessFactors career site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_pgande_jobs(roles, days=7):
    """Return PG&E jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.pge.com/search/?q=&locationsearch=&optionsFacetsDD_country=",
        roles,
        days,
    )
