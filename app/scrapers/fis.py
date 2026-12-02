"""FIS jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://fis.wd5.myworkdayjobs.com/wday/cxs/fis/SearchJobs/jobs"
BASE_URL = "https://fis.wd5.myworkdayjobs.com/en-US/SearchJobs"


def get_fis_jobs(roles, days=7):
    """Return FIS jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
