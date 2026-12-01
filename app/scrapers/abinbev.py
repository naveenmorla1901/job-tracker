"""Anheuser-Busch InBev (USA) jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://abinbev.wd1.myworkdayjobs.com/wday/cxs/abinbev/USA/jobs"
BASE_URL = "https://abinbev.wd1.myworkdayjobs.com/en-US/USA"


def get_abinbev_jobs(roles, days=7):
    """Return Anheuser-Busch InBev USA jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
