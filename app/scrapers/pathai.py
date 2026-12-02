"""PathAI jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_pathai_jobs(roles, days=7):
    """Return PathAI jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("pathai", roles, days)
