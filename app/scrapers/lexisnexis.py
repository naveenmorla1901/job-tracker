"""LexisNexis jobs from its RELX Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://relx.wd3.myworkdayjobs.com/wday/cxs/relx/lexisnexislegal/jobs"
BASE_URL = "https://relx.wd3.myworkdayjobs.com/en-US/lexisnexislegal"


def get_lexisnexis_jobs(roles, days=7):
    """Return LexisNexis jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
