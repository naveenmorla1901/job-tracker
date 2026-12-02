"""MLabs jobs from its Workable board."""
from app.scrapers.ats_boards import fetch_workable_jobs


def get_mlabs_jobs(roles, days=7):
    """Return MLabs jobs posted in the last `days` days, grouped by role."""
    return fetch_workable_jobs("mlabs", roles, days)
