"""The Nuclear Company jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_thenuclearcompany_jobs(roles, days=7):
    """Return The Nuclear Company jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("thenuclearcompany", roles, days)
