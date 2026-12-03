"""Agilent Technologies jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://agilent.wd5.myworkdayjobs.com/wday/cxs/agilent/Agilent_Careers/jobs"
BASE_URL = "https://agilent.wd5.myworkdayjobs.com/en-US/Agilent_Careers"


def get_agilent_jobs(roles, days=7):
    """Return Agilent jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
