"""Internet Brands jobs from its Jobvite board."""
from app.scrapers.ats_boards import fetch_jobvite_jobs


def get_internetbrands_jobs(roles, days=7):
    """Return Internet Brands jobs posted in the last `days` days, grouped by role."""
    return fetch_jobvite_jobs("internetbrands", roles, days)
