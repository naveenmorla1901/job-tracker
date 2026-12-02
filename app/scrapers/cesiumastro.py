"""CesiumAstro jobs from its Lever board."""
from app.scrapers.ats_boards import fetch_lever_jobs


def get_cesiumastro_jobs(roles, days=7):
    """Return CesiumAstro jobs posted in the last `days` days, grouped by role."""
    return fetch_lever_jobs("CesiumAstro", roles, days)
