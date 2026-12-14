"""Maze Tx jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_mazetx_jobs(roles, days=7):
    """Return Maze Tx jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("mazetherapeutics", roles, days)
