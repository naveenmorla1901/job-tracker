"""Olson Kundig jobs from its JazzHR board."""
from app.scrapers.ats_boards import fetch_jazzhr_jobs


def get_olsonkundig_jobs(roles, days=7):
    """Return Olson Kundig jobs posted in the last `days` days, grouped by role."""
    return fetch_jazzhr_jobs("olsonkundig", roles, days)
