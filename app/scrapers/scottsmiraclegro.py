"""Scotts Miracle-Gro jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://scottsmiraclegro.wd5.myworkdayjobs.com/wday/cxs/scottsmiraclegro/SMGExternal/jobs"
BASE_URL = "https://scottsmiraclegro.wd5.myworkdayjobs.com/en-US/SMGExternal"


def get_scottsmiraclegro_jobs(roles, days=7):
    """Return Scotts Miracle-Gro jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
