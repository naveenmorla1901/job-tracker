"""White Castle jobs from its m-cloud career site (careers.whitecastle.com)."""
from app.scrapers.ats_boards import fetch_mcloud_jobs

ORG_ID = "1894"


def get_whitecastle_jobs(roles, days=7):
    """Return White Castle jobs posted in the last `days` days, grouped by role."""
    return fetch_mcloud_jobs(ORG_ID, roles, days)
