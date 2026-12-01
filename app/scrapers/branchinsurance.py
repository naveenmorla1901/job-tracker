"""Branch Insurance jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_branchinsurance_jobs(roles, days=7):
    """Return Branch Insurance jobs posted in the last `days` days."""
    return fetch_ashby_jobs("BranchInsurance", roles, days)
