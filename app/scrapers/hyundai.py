"""Hyundai Motor America jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_hyundai_jobs(roles, days=7):
    """Return Hyundai Motor America jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs("https://careers-americas.hyundai.com/search", roles, days)
