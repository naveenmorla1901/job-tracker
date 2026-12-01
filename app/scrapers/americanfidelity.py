"""American Fidelity jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://americanfidelity.wd5.myworkdayjobs.com/wday/cxs/americanfidelity/External/jobs"
BASE_URL = "https://americanfidelity.wd5.myworkdayjobs.com/en-US/External"


def get_americanfidelity_jobs(roles, days=7):
    """Return American Fidelity jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
