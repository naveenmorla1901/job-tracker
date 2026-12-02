"""Rocket Companies jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://quickenloans.wd5.myworkdayjobs.com/wday/cxs/quickenloans/rocket_careers/jobs"
BASE_URL = "https://quickenloans.wd5.myworkdayjobs.com/en-US/rocket_careers"


def get_quickenloans_jobs(roles, days=7):
    """Return Rocket Companies jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
