"""Intellinetics jobs from its BambooHR board."""
from app.scrapers.ats_boards import fetch_bamboohr_jobs


def get_intellinetics_jobs(roles, days=7):
    """Return Intellinetics jobs posted in the last `days` days, grouped by role."""
    return fetch_bamboohr_jobs("intellinetics", roles, days)
