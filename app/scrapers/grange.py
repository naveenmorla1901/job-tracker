"""Grange Insurance jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

HOST = "recruiting.ultipro.com"
TENANT = "GRA1009GMC"
BOARD = "59c4f4ab-af79-401b-8093-07af99fb34ac"


def get_grange_jobs(roles, days=7):
    """Return Grange Insurance jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
