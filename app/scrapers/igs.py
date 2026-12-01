"""IGS Energy jobs from its Workday board.

Legacy module name kept so existing COMPANY_NAMES / history stay aligned;
implementation matches ``igsenergy``.
"""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://igsenergy.wd1.myworkdayjobs.com/wday/cxs/igsenergy/IGS/jobs"
BASE_URL = "https://igsenergy.wd1.myworkdayjobs.com/en-US/IGS"


def get_igs_jobs(roles, days=7):
    """Return IGS Energy jobs posted in the last `days` days."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
