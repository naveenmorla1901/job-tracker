"""Jabil jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://jabil.wd5.myworkdayjobs.com/wday/cxs/jabil/Jabil_Careers/jobs"
BASE_URL = "https://jabil.wd5.myworkdayjobs.com/en-US/Jabil_Careers"


def get_jabil_jobs(roles, days=7):
    """Return Jabil jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
