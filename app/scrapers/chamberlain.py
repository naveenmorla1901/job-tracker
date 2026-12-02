"""Chamberlain Group jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://chamberlain.wd1.myworkdayjobs.com/wday/cxs/chamberlain/Chamberlain_Group/jobs"
BASE_URL = "https://chamberlain.wd1.myworkdayjobs.com/en-US/Chamberlain_Group"


def get_chamberlain_jobs(roles, days=7):
    """Return Chamberlain Group jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
