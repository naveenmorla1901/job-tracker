"""ResMed jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://resmed.wd3.myworkdayjobs.com/wday/cxs/resmed/Resmed_External_Careers/jobs"
BASE_URL = "https://resmed.wd3.myworkdayjobs.com/en-US/Resmed_External_Careers"


def get_resmed_jobs(roles, days=7):
    """Return ResMed jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
