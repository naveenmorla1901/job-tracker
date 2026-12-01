"""Northeastern University jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://northeastern.wd1.myworkdayjobs.com/wday/cxs/northeastern/careers/jobs"
BASE_URL = "https://northeastern.wd1.myworkdayjobs.com/en-US/careers"


def get_northeastern_jobs(roles, days=7):
    """Return Northeastern University jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
