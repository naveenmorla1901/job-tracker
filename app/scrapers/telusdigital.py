"""TELUS Digital / WillowTree jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_telusdigital_jobs(roles, days=7):
    """Return TELUS Digital jobs posted in the last `days` days."""
    return fetch_ashby_jobs("telus-digital", roles, days)
