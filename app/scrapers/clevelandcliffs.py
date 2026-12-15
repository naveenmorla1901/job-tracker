"""Cleveland-Cliffs jobs from its m-cloud career site (careers.clevelandcliffs.com)."""
from app.scrapers.ats_boards import fetch_mcloud_jobs

ORG_ID = "2205"


def get_clevelandcliffs_jobs(roles, days=7):
    """Return Cleveland-Cliffs jobs posted in the last `days` days, grouped by role."""
    return fetch_mcloud_jobs(ORG_ID, roles, days)
