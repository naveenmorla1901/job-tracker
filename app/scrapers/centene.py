"""Centene jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://centene.wd5.myworkdayjobs.com/wday/cxs/centene/centene_external/jobs"
BASE_URL = "https://centene.wd5.myworkdayjobs.com/en-US/centene_external"


def get_centene_jobs(roles, days=7):
    """Return Centene jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
