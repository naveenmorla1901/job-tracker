"""AstraZeneca jobs from its Workday board.

The old custom scraper downloaded every posting's detail page once per role
search and ignored ``postedOn``, so a posting that matched several of the 22
roles was fetched several times. The shared fetcher caches details by job id and
skips pages the search result already reports as older than the window, which
cuts Workday traffic without changing the jobs it keeps.
"""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://astrazeneca.wd3.myworkdayjobs.com/wday/cxs/astrazeneca/Careers/jobs"
BASE_URL = "https://astrazeneca.wd3.myworkdayjobs.com/en-US/Careers"


def get_az_jobs(roles, days=7):
    """Return AstraZeneca jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
