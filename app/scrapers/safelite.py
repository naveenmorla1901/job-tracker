"""Safelite Group jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://belron.wd3.myworkdayjobs.com/wday/cxs/belron/Safelite_Careers/jobs"
BASE_URL = "https://belron.wd3.myworkdayjobs.com/en-US/Safelite_Careers"


def get_safelite_jobs(roles, days=7):
    """Return Safelite Group jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
