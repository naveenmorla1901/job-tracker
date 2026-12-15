"""Honeycomb Insurance jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_honeycombinsurance_jobs(roles, days=7):
    """Return Honeycomb Insurance jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("honeycombinsurance", roles, days)
