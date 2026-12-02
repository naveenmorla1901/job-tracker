"""Run one full scraper cycle (safe under ProcessPool spawn)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.scheduler.jobs import run_all_scrapers


if __name__ == "__main__":
    run_all_scrapers()
