"""Gap Inc. jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://gapinc.wd1.myworkdayjobs.com/wday/cxs/gapinc/gapinc/jobs"
BASE_URL = "https://gapinc.wd1.myworkdayjobs.com/en-US/gapinc"


def get_gapinc_jobs(roles, days=7):
    """Return Gap Inc. jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
