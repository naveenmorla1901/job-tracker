"""HomeTown Ticketing jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://hometownticketing.wd108.myworkdayjobs.com/wday/cxs/hometownticketing/hometowncareers/jobs"
BASE_URL = "https://hometownticketing.wd108.myworkdayjobs.com/en-US/hometowncareers"


def get_hometownticketing_jobs(roles, days=7):
    """Return HomeTown Ticketing jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
