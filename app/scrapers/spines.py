"""Spines jobs from its Comeet board."""
from app.scrapers.ats_boards import fetch_comeet_jobs

# Public company id + careers-page token from https://www.comeet.com/jobs/spines/2B.001
COMPANY_UID = "2B.001"
TOKEN = "B214DE74DE742C6B2142C637A5016422C84"


def get_spines_jobs(roles, days=7):
    """Return Spines jobs posted in the last `days` days, grouped by role."""
    return fetch_comeet_jobs(COMPANY_UID, TOKEN, roles, days)
