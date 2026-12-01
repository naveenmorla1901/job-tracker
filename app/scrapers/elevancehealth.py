"""Elevance Health jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://elevancehealth.wd1.myworkdayjobs.com/wday/cxs/elevancehealth/ANT/jobs"
BASE_URL = "https://elevancehealth.wd1.myworkdayjobs.com/en-US/ANT"


def get_elevancehealth_jobs(roles, days=7):
    """Return Elevance Health jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
