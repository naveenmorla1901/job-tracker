"""Freudenberg-NOK jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://freudenberg.wd3.myworkdayjobs.com/wday/cxs/freudenberg/freudenberg-group/jobs"
BASE_URL = "https://freudenberg.wd3.myworkdayjobs.com/en-US/freudenberg-group"


def get_freudenberg_jobs(roles, days=7):
    """Return Freudenberg-NOK jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
