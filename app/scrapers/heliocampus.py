"""HelioCampus jobs from its TeamTailor board."""
from app.scrapers.ats_boards import fetch_teamtailor_jobs


def get_heliocampus_jobs(roles, days=7):
    """Return HelioCampus jobs posted in the last `days` days, grouped by role."""
    return fetch_teamtailor_jobs("heliocampus.teamtailor.com", roles, days)
