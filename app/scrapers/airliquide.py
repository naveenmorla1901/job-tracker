"""Air Liquide jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://airliquidehr.wd3.myworkdayjobs.com/wday/cxs/airliquidehr/AirLiquideExternalCareer/jobs"
BASE_URL = "https://airliquidehr.wd3.myworkdayjobs.com/en-US/AirLiquideExternalCareer"


def get_airliquide_jobs(roles, days=7):
    """Return Air Liquide jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
