"""Children's Healthcare of Atlanta jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://choa.wd12.myworkdayjobs.com/wday/cxs/choa/externalcareers/jobs"
BASE_URL = "https://choa.wd12.myworkdayjobs.com/en-US/externalcareers"


def get_choa_jobs(roles, days=7):
    """Return Children's Healthcare of Atlanta jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
