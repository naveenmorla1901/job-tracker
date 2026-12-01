"""City of Dallas jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://dallascityhall.wd5.myworkdayjobs.com/wday/cxs/dallascityhall/CODCareers/jobs"
BASE_URL = "https://dallascityhall.wd5.myworkdayjobs.com/en-US/CODCareers"


def get_dallascityhall_jobs(roles, days=7):
    """Return City of Dallas jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
