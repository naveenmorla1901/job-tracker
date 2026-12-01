"""Licking Memorial Health Systems jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

HOST = "recruiting.ultipro.com"
TENANT = "LIC1000LMHS"
BOARD = "3a2849cd-0da6-4a57-813a-80b366fb0172"


def get_lickingmemorial_jobs(roles, days=7):
    """Return Licking Memorial Health Systems jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
