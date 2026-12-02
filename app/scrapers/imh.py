"""Intermountain Health jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://imh.wd108.myworkdayjobs.com/wday/cxs/imh/IntermountainCareers/jobs"
BASE_URL = "https://imh.wd108.myworkdayjobs.com/en-US/IntermountainCareers"


def get_imh_jobs(roles, days=7):
    """Return Intermountain Health jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
