"""Cirrus Logic jobs from its EU-hosted Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_cirruslogic_jobs(roles, days=7):
    """Return Cirrus Logic jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("cirrus", roles, days, api_host="api.eu.lever.co")
