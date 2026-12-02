"""Activision Blizzard jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://xboxgaming.wd1.myworkdayjobs.com/wday/cxs/xboxgaming/External/jobs"
BASE_URL = "https://xboxgaming.wd1.myworkdayjobs.com/en-US/External"


def get_xboxgaming_jobs(roles, days=7):
    """Return Activision Blizzard jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
