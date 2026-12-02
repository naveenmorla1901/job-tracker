"""Capital Group jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://capgroup.wd1.myworkdayjobs.com/wday/cxs/capgroup/capitalgroupcareers/jobs"
BASE_URL = "https://capgroup.wd1.myworkdayjobs.com/en-US/capitalgroupcareers"


def get_capitalgroup_jobs(roles, days=7):
    """Return Capital Group jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
