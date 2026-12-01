"""Skechers jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://skechers.wd5.myworkdayjobs.com/wday/cxs/skechers/One-career-site/jobs"
BASE_URL = "https://skechers.wd5.myworkdayjobs.com/en-US/One-career-site"


def get_skechers_jobs(roles, days=7):
    """Return Skechers jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
