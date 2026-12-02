"""Alight jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://alight.wd504.myworkdayjobs.com/wday/cxs/alight/Careers/jobs"
BASE_URL = "https://alight.wd504.myworkdayjobs.com/en-US/Careers"


def get_alight_jobs(roles, days=7):
    """Return Alight jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
