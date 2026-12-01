"""Anduril Industries jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_anduril_jobs(roles, days=7):
    """Return Anduril Industries jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("andurilindustries", roles, days)
