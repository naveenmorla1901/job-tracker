"""Installed Building Products (IBP) jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

HOST = "recruiting.ultipro.com"
TENANT = "IBP1000IBP"
BOARD = "bfc73ebf-09a2-4831-a2a8-5d7cb5926e1a"


def get_ibp_jobs(roles, days=7):
    """Return Installed Building Products jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
