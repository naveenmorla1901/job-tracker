"""Globe Life jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://globelife.wd5.myworkdayjobs.com/wday/cxs/globelife/Globe-Life-Careers/jobs"
BASE_URL = "https://globelife.wd5.myworkdayjobs.com/en-US/Globe-Life-Careers"


def get_globelife_jobs(roles, days=7):
    """Return Globe Life jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
