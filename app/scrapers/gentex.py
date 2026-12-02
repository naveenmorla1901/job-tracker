"""Gentex Corporation jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://gentex.wd5.myworkdayjobs.com/wday/cxs/gentex/Gentex/jobs"
BASE_URL = "https://gentex.wd5.myworkdayjobs.com/en-US/Gentex"


def get_gentex_jobs(roles, days=7):
    """Return Gentex Corporation jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
