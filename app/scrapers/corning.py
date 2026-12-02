"""Corning jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_corning_jobs(roles, days=7):
    """Return Corning jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://corningjobs.corning.com/search/?createNewAlert=false&q=&locationsearch=&optionsFacetsDD_country=", roles, days)
