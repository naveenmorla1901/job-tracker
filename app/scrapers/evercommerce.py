"""EverCommerce jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://evercommerce.wd1.myworkdayjobs.com/wday/cxs/evercommerce/EverCommerce_Careers/jobs"
BASE_URL = "https://evercommerce.wd1.myworkdayjobs.com/en-US/EverCommerce_Careers"


def get_evercommerce_jobs(roles, days=7):
    """Return EverCommerce jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
