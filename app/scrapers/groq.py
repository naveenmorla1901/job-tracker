"""Groq jobs from its Gem board."""
from app.scrapers.ats_boards import fetch_gem_jobs


def get_groq_jobs(roles, days=7):
    """Return Groq jobs posted in the last `days` days, grouped by role."""
    return fetch_gem_jobs("groq", roles, days)
