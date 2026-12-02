"""PROS jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://pros.wd5.myworkdayjobs.com/wday/cxs/pros/PROS_Careers/jobs"
BASE_URL = "https://pros.wd5.myworkdayjobs.com/en-US/PROS_Careers"


def get_pros_jobs(roles, days=7):
    """Return PROS jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
