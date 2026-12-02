"""Centric Consulting jobs from its Taleo board."""
from app.scrapers.ats_boards import fetch_taleo_jobs


def get_centricconsulting_jobs(roles, days=7):
    """Return Centric Consulting jobs posted in the last `days` days."""
    return fetch_taleo_jobs(
        "https://phg.tbe.taleo.net/phg02/ats/careers/v2/jobSearch?act=redirectCwsV2&cws=38&org=CENTCONS",
        roles,
        days,
    )
