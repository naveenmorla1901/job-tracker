"""Raymond James jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://raymondjames.wd1.myworkdayjobs.com/wday/cxs/raymondjames/RaymondJamesCareers/jobs"
BASE_URL = "https://raymondjames.wd1.myworkdayjobs.com/en-US/RaymondJamesCareers"


def get_raymondjames_jobs(roles, days=7):
    """Return Raymond James jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
