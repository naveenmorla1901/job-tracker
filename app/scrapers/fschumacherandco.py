"""F. Schumacher & Co jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_fschumacherandco_jobs(roles, days=7):
    """Return F. Schumacher & Co jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("fschumacherco", roles, days)
