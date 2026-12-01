"""CorVel jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

HOST = "recruiting2.ultipro.com"
TENANT = "COR1025CVEL"
BOARD = "661856a2-40b3-49f9-ab1e-9845cfac508d"


def get_corvel_jobs(roles, days=7):
    """Return CorVel jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
