"""Judi Health/Capital Rx jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_judihealthcapitalrx_jobs(roles, days=7):
    """Return Judi Health/Capital Rx jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("judihealth", roles, days)
