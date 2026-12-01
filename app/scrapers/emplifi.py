"""Emplifi jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_emplifi_jobs(roles, days=7):
    """Return Emplifi jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("emplifi", roles, days)
