"""Software Engineering Institute jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://cmu.wd115.myworkdayjobs.com/wday/cxs/cmu/SEI/jobs"
BASE_URL = "https://cmu.wd115.myworkdayjobs.com/en-US/SEI"


def get_sei_jobs(roles, days=7):
    """Return Software Engineering Institute jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
