"""SS&C Technologies jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://wd1.myworkdaysite.com/wday/cxs/ssctech/SSCTechnologies/jobs"
BASE_URL = "https://wd1.myworkdaysite.com/recruiting/ssctech/SSCTechnologies"


def get_ssctech_jobs(roles, days=7):
    """Return SS&C Technologies jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
