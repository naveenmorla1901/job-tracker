"""Costco jobs from its Taleo board."""
from app.scrapers.ats_boards import fetch_taleo_jobs


def get_costco_jobs(roles, days=7):
    """Return Costco jobs posted in the last `days` days, grouped by role."""
    return fetch_taleo_jobs("https://phf.tbe.taleo.net/phf02/ats/careers/v2/searchResults?org=COSTCO&cws=41", roles, days)
