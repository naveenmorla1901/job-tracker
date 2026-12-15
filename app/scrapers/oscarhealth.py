"""Oscar Health jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_oscarhealth_jobs(roles, days=7):
    """Return Oscar Health jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("oscar", roles, days)
