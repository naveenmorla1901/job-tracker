"""Battelle jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_battelle_jobs(roles, days=7):
    """Return Battelle jobs posted in the last `days` days."""
    return fetch_phenom_jobs(
        "https://jobs.battelle.org",
        roles,
        days,
        locale_path="/us/en",
    )
