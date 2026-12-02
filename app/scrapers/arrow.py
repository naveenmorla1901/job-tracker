"""Arrow Electronics jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://arrow.wd1.myworkdayjobs.com/wday/cxs/arrow/AC/jobs"
BASE_URL = "https://arrow.wd1.myworkdayjobs.com/en-US/AC"


def get_arrow_jobs(roles, days=7):
    """Return Arrow Electronics jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
