"""OneOncology jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://oneoncology.wd1.myworkdayjobs.com/wday/cxs/oneoncology/OneOncology/jobs"
BASE_URL = "https://oneoncology.wd1.myworkdayjobs.com/en-US/OneOncology"


def get_oneoncology_jobs(roles, days=7):
    """Return OneOncology jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
