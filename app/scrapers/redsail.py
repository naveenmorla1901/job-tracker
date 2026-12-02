"""RedSail Technologies jobs from its UKG/UltiPro board."""
from app.scrapers.ats_boards import fetch_ukg_ultipro_jobs


def get_redsail_jobs(roles, days=7):
    """Return RedSail Technologies jobs posted in the last `days` days, grouped by role."""
    return fetch_ukg_ultipro_jobs("recruiting2.ultipro.com", "SMI1009KONA", "5ddac4cc-ec35-463e-ad66-e3fcb1135085", roles, days)
