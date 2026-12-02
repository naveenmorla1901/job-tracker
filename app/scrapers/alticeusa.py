"""Altice USA / Optimum jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_alticeusa_jobs(roles, days=7):
    """Return Altice USA jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://www.optimumcareers.com/search/?q=&locationsearch=&optionsFacetsDD_country=",
        roles,
        days,
    )
