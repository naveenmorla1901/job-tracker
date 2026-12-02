"""Bristol Myers Squibb jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://bristolmyerssquibb.wd5.myworkdayjobs.com/wday/cxs/bristolmyerssquibb/BMS/jobs"
BASE_URL = "https://bristolmyerssquibb.wd5.myworkdayjobs.com/en-US/BMS"


def get_bms_jobs(roles, days=7):
    """Return Bristol Myers Squibb jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
