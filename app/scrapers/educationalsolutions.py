"""Educational Solutions jobs from its Paylocity job board."""
from app.scrapers.ats_boards import fetch_paylocity_jobs


def get_educationalsolutions_jobs(roles, days=7):
    """Return Educational Solutions jobs posted in the last `days` days, grouped by role."""
    return fetch_paylocity_jobs(
        "080ddd2e-8714-47d8-9917-98aa5feba3b5/Educational-Solutions-Company",
        roles,
        days,
    )
