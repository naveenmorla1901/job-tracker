"""Gunnison Valley Health jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs


def get_gunnisonvalleyhealth_jobs(roles, days=7):
    """Return Gunnison Valley Health jobs posted in the last `days` days, grouped by role."""
    return fetch_ukg_ultipro_jobs("recruiting2.ultipro.com", "GUN1002GNSO", "7d509108-fbb4-44e1-823a-c3d39950b43a", roles, days)
