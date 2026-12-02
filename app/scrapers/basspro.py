"""Bass Pro Shops jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://basspro.wd1.myworkdayjobs.com/wday/cxs/basspro/careers/jobs"
BASE_URL = "https://basspro.wd1.myworkdayjobs.com/en-US/careers"


def get_basspro_jobs(roles, days=7):
    """Return Bass Pro Shops jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
