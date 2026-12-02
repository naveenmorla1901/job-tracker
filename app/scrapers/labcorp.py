"""LabCorp jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://labcorp.wd1.myworkdayjobs.com/wday/cxs/labcorp/External/jobs"
BASE_URL = "https://labcorp.wd1.myworkdayjobs.com/en-US/External"


def get_labcorp_jobs(roles, days=7):
    """Return LabCorp jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
