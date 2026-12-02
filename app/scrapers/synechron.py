"""Synechron jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://synechron.wd1.myworkdayjobs.com/wday/cxs/synechron/SynechronCareers/jobs"
BASE_URL = "https://synechron.wd1.myworkdayjobs.com/en-US/SynechronCareers"


def get_synechron_jobs(roles, days=7):
    """Return Synechron jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
