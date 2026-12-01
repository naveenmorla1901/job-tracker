"""CAS (Chemical Abstracts Service / American Chemical Society) jobs from UKG."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs

# Sheet URL used an older board id; the live portal redirects to this board.
HOST = "recruiting.ultipro.com"
TENANT = "AME1095ACHM"
BOARD = "c52f9a39-fdc5-4ae2-9eaf-cb8a7bda923e"


def get_cas_jobs(roles, days=7):
    """Return CAS jobs posted in the last `days` days."""
    return fetch_ukg_ultipro_jobs(HOST, TENANT, BOARD, roles, days)
