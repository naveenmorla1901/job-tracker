"""Concentrix jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://cnx.wd1.myworkdayjobs.com/wday/cxs/cnx/external_global/jobs"
BASE_URL = "https://cnx.wd1.myworkdayjobs.com/en-US/external_global"


def get_concentrix_jobs(roles, days=7):
    """Return Concentrix jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
