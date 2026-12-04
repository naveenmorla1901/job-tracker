"""Ashland jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://ashland.wd12.myworkdayjobs.com/wday/cxs/ashland/AshlandCareers1/jobs"
BASE_URL = "https://ashland.wd12.myworkdayjobs.com/en-US/AshlandCareers1"


def get_ashland_jobs(roles, days=7):
    """Return Ashland jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
