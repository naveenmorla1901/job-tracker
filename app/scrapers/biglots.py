"""Big Lots jobs from its UKG job board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

HOST = "myhrcenter.rec.pro.ukg.net"
TENANT = "VAR1003VARW"
BOARD = "130290fb-239c-4d7f-a808-643cd4aaf114"


def get_biglots_jobs(roles, days=7):
    """Return Big Lots jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
