"""Ernst & Young jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_ey_jobs(roles, days=7):
    """Return Ernst & Young jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://careers.ey.com/search/?createNewAlert=false&q=&optionsFacetsDD_customfield1=",
        roles,
        days,
    )
