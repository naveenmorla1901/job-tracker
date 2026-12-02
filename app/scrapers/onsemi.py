"""ON Semiconductor jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_onsemi_jobs(roles, days=7):
    """Return ON Semiconductor jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("hctz.fa.us2.oraclecloud.com", "CX_1001", roles, days)
