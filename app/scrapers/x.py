"""X jobs. X Corp merged into xAI, and xAI now hires through SpaceX's Greenhouse
board (spacexsi.com/careers). Its old Workday site (twitter.wd5) and its own
Greenhouse board (xai) are both gone; the merge uses the "SpaceXSI" program on
SpaceX's board, which also carries Starlink, Starship, and other SpaceX programs.
"""
from app.scrapers.ats_boards import fetch_greenhouse_jobs

BOARD = "spacex"
PROGRAM = "SpaceXSI"


def get_x_jobs(roles, days=7):
    """Return X / xAI jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs(BOARD, roles, days, program=PROGRAM)
