"""Quest Diagnostics jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_questdiagnostics_jobs(roles, days=7):
    """Return Quest Diagnostics jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("hdox.fa.us6.oraclecloud.com", "CX_1", roles, days)
