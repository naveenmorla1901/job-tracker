"""Adobe jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://adobe.wd5.myworkdayjobs.com/wday/cxs/adobe/external_experienced/jobs"
BASE_URL = "https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced"


def get_adobe_jobs(roles, days=7):
    """Return Adobe jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
