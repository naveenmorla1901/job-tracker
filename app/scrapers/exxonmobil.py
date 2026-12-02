"""ExxonMobil jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_exxonmobil_jobs(roles, days=7):
    """Return ExxonMobil jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://jobs.exxonmobil.com/search/?createNewAlert=false&q=&locationsearch=&optionsFacetsDD_country=", roles, days)
