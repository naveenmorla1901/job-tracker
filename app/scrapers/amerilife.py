"""AmeriLife jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://amerilife.wd5.myworkdayjobs.com/wday/cxs/amerilife/External/jobs"
BASE_URL = "https://amerilife.wd5.myworkdayjobs.com/en-US/External"


def get_amerilife_jobs(roles, days=7):
    """Return AmeriLife jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
