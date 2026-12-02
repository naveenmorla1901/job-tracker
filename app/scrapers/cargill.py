"""Cargill jobs from its TalentBrew / Radancy board."""
from app.scrapers.ats_boards import fetch_talentbrew_jobs


def get_cargill_jobs(roles, days=7):
    """Return Cargill jobs posted in the last `days` days, grouped by role."""
    return fetch_talentbrew_jobs("https://careers.cargill.com/en", roles, days)
