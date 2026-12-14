"""HCLTech jobs from its SuccessFactors career site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_hcltech_jobs(roles, days=7):
    """Return HCLTech jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.hcltech.com/search/?q=&locationsearch=&optionsFacetsDD_country=",
        roles,
        days,
    )
