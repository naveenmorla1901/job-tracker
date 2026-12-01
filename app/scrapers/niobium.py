"""Niobium Microsystems jobs from its BambooHR board."""
from app.scrapers.ats_boards import fetch_bamboohr_jobs


def get_niobium_jobs(roles, days=7):
    """Return Niobium Microsystems jobs posted in the last `days` days."""
    return fetch_bamboohr_jobs("niobium", roles, days)
