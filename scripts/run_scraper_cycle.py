"""Run one full scraper cycle (safe under ProcessPool spawn)."""
from app.scheduler.jobs import run_all_scrapers


if __name__ == "__main__":
    run_all_scrapers()
