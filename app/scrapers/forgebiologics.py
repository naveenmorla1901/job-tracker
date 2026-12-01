"""Forge Biologics jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_forgebiologics_jobs(roles, days=7):
    """Return Forge Biologics jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("forgebiologics", roles, days)
