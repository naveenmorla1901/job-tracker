"""Mercedes-Benz R&D North America jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_mbrdna_jobs(roles, days=7):
    """Return Mercedes-Benz R&D North America jobs posted in the last `days` days."""
    return fetch_lever_jobs("MBRDNA", roles, days)
