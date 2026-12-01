"""Smith (formerly Dynamit) jobs from its BambooHR board."""
from app.scrapers.ats_boards import fetch_bamboohr_jobs


def get_smith_jobs(roles, days=7):
    """Return Smith jobs posted in the last `days` days."""
    return fetch_bamboohr_jobs("smith", roles, days)
