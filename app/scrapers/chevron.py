"""Chevron jobs from its TalentBrew / Radancy board."""
from app.scrapers.ats_boards import fetch_talentbrew_jobs


def get_chevron_jobs(roles, days=7):
    """Return Chevron jobs posted in the last `days` days, grouped by role."""
    return fetch_talentbrew_jobs("https://careers.chevron.com", roles, days)
