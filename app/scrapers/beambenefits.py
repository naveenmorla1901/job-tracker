"""Beam Benefits jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_beambenefits_jobs(roles, days=7):
    """Return Beam Benefits jobs posted in the last `days` days."""
    return fetch_rippling_jobs("beam-benefits", roles, days)
