"""PayPal jobs from its Eightfold board."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_paypal_jobs(roles, days=7):
    """Return PayPal jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://paypal.eightfold.ai", "paypal.com", roles, days)
