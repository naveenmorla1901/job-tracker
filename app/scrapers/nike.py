"""Nike jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://nike.wd1.myworkdayjobs.com/wday/cxs/nike/nke/jobs"
BASE_URL = "https://nike.wd1.myworkdayjobs.com/en-US/nke"


def get_nike_jobs(roles, days=7):
    """Return Nike jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
