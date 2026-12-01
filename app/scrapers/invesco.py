"""Invesco jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://invesco.wd1.myworkdayjobs.com/wday/cxs/invesco/IVZ/jobs"
BASE_URL = "https://invesco.wd1.myworkdayjobs.com/en-US/IVZ"


def get_invesco_jobs(roles, days=7):
    """Return Invesco jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
