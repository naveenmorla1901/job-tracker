"""FICO jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://fico.wd1.myworkdayjobs.com/wday/cxs/fico/External/jobs"
BASE_URL = "https://fico.wd1.myworkdayjobs.com/en-US/External"


def get_fico_jobs(roles, days=7):
    """Return FICO jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
