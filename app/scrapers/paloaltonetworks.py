"""Palo Alto Networks jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://paloaltonetworks.wd5.myworkdayjobs.com/wday/cxs/paloaltonetworks/panwexternalcareers/jobs"
BASE_URL = "https://paloaltonetworks.wd5.myworkdayjobs.com/en-US/panwexternalcareers"


def get_paloaltonetworks_jobs(roles, days=7):
    """Return Palo Alto Networks jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
