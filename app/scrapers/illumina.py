"""Illumina jobs from its Workday board.

The board is US-only, so the shared fetcher keeps the country facet the old
custom scraper used. The custom version fetched every job's detail page once per
role search and ignored ``postedOn``, which multiplied Workday requests across
the 22 role searches. The shared fetcher dedupes detail pages by job id and
skips pages the search result already reports as older than the window.
"""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://illumina.wd1.myworkdayjobs.com/wday/cxs/illumina/illumina-careers/jobs"
BASE_URL = "https://illumina.wd1.myworkdayjobs.com/en-US/illumina-careers"
US_COUNTRY_FACET = {"locationCountry": ["bc33aa3152ec42d4995f4791a106ed09"]}


def get_illumina_jobs(roles, days=7):
    """Return Illumina jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(
        API_URL,
        BASE_URL,
        roles,
        days,
        applied_facets=US_COUNTRY_FACET,
    )
