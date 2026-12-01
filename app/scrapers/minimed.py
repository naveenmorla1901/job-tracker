"""MiniMed (Medtronic Diabetes) jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://mdtkangaroo.wd108.myworkdayjobs.com/wday/cxs/mdtkangaroo/MiniMedCareers/jobs"
BASE_URL = "https://mdtkangaroo.wd108.myworkdayjobs.com/en-US/MiniMedCareers"


def get_minimed_jobs(roles, days=7):
    """Return MiniMed jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
