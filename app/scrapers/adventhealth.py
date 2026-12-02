"""AdventHealth jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://adventhealth.wd12.myworkdayjobs.com/wday/cxs/adventhealth/AH_External_Career_Site/jobs"
BASE_URL = "https://adventhealth.wd12.myworkdayjobs.com/en-US/AH_External_Career_Site"


def get_adventhealth_jobs(roles, days=7):
    """Return AdventHealth jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
