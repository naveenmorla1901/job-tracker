"""Abercrombie & Fitch jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://abercrombie.wd108.myworkdayjobs.com/wday/cxs/abercrombie/anf/jobs"
BASE_URL = "https://abercrombie.wd108.myworkdayjobs.com/en-US/anf"


def get_abercrombie_jobs(roles, days=7):
    """Return Abercrombie & Fitch jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
