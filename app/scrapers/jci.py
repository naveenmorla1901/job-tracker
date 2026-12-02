"""Johnson Controls jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://jci.wd5.myworkdayjobs.com/wday/cxs/jci/JCI/jobs"
BASE_URL = "https://jci.wd5.myworkdayjobs.com/en-US/JCI"


def get_jci_jobs(roles, days=7):
    """Return Johnson Controls jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
