"""WorldQuant jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_worldquant_jobs(roles, days=7):
    """Return WorldQuant jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("worldquant", roles, days)
