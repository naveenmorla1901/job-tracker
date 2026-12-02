"""Cengage Group jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://cengage.wd5.myworkdayjobs.com/wday/cxs/cengage/CengageNorthAmericaCareers/jobs"
BASE_URL = "https://cengage.wd5.myworkdayjobs.com/en-US/CengageNorthAmericaCareers"


def get_cengage_jobs(roles, days=7):
    """Return Cengage Group jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
