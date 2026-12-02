"""SAP jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_sap_jobs(roles, days=7):
    """Return SAP jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers.sap.com/search/", roles, days)
