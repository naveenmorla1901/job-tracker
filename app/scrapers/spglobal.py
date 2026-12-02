"""S&P Global jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://spgi.wd5.myworkdayjobs.com/wday/cxs/spgi/SPGI_Careers/jobs"
BASE_URL = "https://spgi.wd5.myworkdayjobs.com/en-US/SPGI_Careers"


def get_spglobal_jobs(roles, days=7):
    """Return S&P Global jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
