"""KeyBank jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://keybank.wd5.myworkdayjobs.com/wday/cxs/keybank/External_Career_Site/jobs"
BASE_URL = "https://keybank.wd5.myworkdayjobs.com/en-US/External_Career_Site"


def get_keybank_jobs(roles, days=7):
    """Return KeyBank jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
