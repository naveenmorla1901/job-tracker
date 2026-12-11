"""Run one scraper on the deployed host and record its result.

The manual "Kick scraper cycle" workflow uses this to verify a repair in
production without waiting for the hourly cycle.

    python scripts/run_one_scraper.py abbott
    python scripts/run_one_scraper.py abbott --dry-run
"""

import argparse
import multiprocessing
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.scrapers import set_workday_budget  # noqa: E402
from app.scheduler.jobs import (  # noqa: E402
    fetch_scraper_output,
    known_jobs_for_scraper,
    record_scraper_result,
    resolve_roles_for_scraper,
)


def enable_workday_pacing():
    """Use the same pacing as a full cycle so manual tests are representative."""
    context = multiprocessing.get_context("spawn")
    slots = context.BoundedSemaphore(
        max(1, int(os.getenv("WORKDAY_MAX_CONCURRENCY", "2")))
    )
    next_time = context.Value("d", 0.0, lock=False)
    lock = context.Lock()
    set_workday_budget(
        slots,
        max(0.0, float(os.getenv("WORKDAY_REQUESTS_PER_SECOND", "0.3"))),
        next_time,
        lock,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("scraper", help="scraper module name, e.g. abbott")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument(
        "--dry-run", action="store_true", help="run the scraper without recording"
    )
    args = parser.parse_args(argv)

    enable_workday_pacing()
    result = fetch_scraper_output(
        args.scraper,
        resolve_roles_for_scraper(args.scraper),
        args.days,
        known_jobs=known_jobs_for_scraper(args.scraper),
    )
    jobs = sum(len(value) for value in (result.get("jobs_data") or {}).values())
    errors = result.get("error_lines") or []
    print(
        "{}: jobs={} errors={} crash={}".format(
            args.scraper, jobs, len(errors), result.get("crash") or "none"
        )
    )
    for line in errors[:10]:
        print("  {}".format(line))

    if args.dry_run:
        return 0

    record_scraper_result(result)
    print("recorded run for {}".format(args.scraper))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
