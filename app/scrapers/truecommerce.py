"""TrueCommerce jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

HOST = "recruiting2.ultipro.com"
TENANT = "TRU1010TRUEC"
BOARD = "d983bb7c-f257-4844-9493-9bc22d4265cd"


def get_truecommerce_jobs(roles, days=7):
    """Return TrueCommerce jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
