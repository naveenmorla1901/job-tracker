"""Darwill jobs from its Paylocity job board."""
from app.scrapers.ats_boards import fetch_paylocity_jobs


def get_darwill_jobs(roles, days=7):
    """Return Darwill jobs posted in the last `days` days, grouped by role."""
    return fetch_paylocity_jobs("bcbb4a77-b701-4d7f-8e5d-aac3d55d4f85/Darwill-Inc", roles, days)
