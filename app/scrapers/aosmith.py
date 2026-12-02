"""A.O. Smith jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_aosmith_jobs(roles, days=7):
    """Return A.O. Smith jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.aosmith.com/search/?q=&locationsearch=&optionsFacetsDD_country=", roles, days)
