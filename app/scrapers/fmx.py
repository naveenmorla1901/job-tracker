"""FMX jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_fmx_jobs(roles, days=7):
    """Return FMX jobs posted in the last `days` days."""
    return fetch_workable_jobs("fmx", roles, days)
