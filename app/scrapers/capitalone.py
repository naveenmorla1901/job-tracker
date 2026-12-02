"""Capital One jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://capitalone.wd12.myworkdayjobs.com/wday/cxs/capitalone/Capital_One/jobs"
BASE_URL = "https://capitalone.wd12.myworkdayjobs.com/en-US/Capital_One"


def get_capitalone_jobs(roles, days=7):
    """Return Capital One jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
