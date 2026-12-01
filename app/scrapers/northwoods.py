"""Northwoods jobs from its BambooHR board."""
from app.scrapers.ats_boards import fetch_bamboohr_jobs


def get_northwoods_jobs(roles, days=7):
    """Return Northwoods jobs posted in the last `days` days."""
    return fetch_bamboohr_jobs("teamnorthwoods", roles, days)
