"""Air Force One jobs from its JazzHR board."""
from app.scrapers.ats_boards import fetch_jazzhr_jobs


def get_airforceone_jobs(roles, days=7):
    """Return Air Force One jobs posted in the last `days` days, grouped by role."""
    return fetch_jazzhr_jobs("airforceone", roles, days)
