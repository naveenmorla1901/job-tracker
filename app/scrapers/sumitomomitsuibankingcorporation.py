"""Sumitomo Mitsui Banking Corporation jobs from its SuccessFactors career site."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_sumitomomitsuibankingcorporation_jobs(roles, days=7):
    """Return Sumitomo Mitsui Banking Corporation jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.smbcgroup.com/search/?q=&locationsearch=&optionsFacetsDD_country=",
        roles,
        days,
    )
