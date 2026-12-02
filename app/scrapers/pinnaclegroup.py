"""PTR Global / Pinnacle Group jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://pinnaclegroup.wd1.myworkdayjobs.com/wday/cxs/pinnaclegroup/PinnacleGroup/jobs"
BASE_URL = "https://pinnaclegroup.wd1.myworkdayjobs.com/en-US/PinnacleGroup"


def get_pinnaclegroup_jobs(roles, days=7):
    """Return PTR Global / Pinnacle Group jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
