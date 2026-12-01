"""AssetWatch jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_assetwatch_jobs(roles, days=7):
    """Return AssetWatch jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("assetwatch", roles, days)
