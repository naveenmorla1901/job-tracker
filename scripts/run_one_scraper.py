"""Run one scraper on the deployed host and record its result.

The manual "Kick scraper cycle" workflow uses this to verify a repair in
production without waiting for the hourly cycle.

    python scripts/run_one_scraper.py abbott
    python scripts/run_one_scraper.py abbott --dry-run
"""

import argparse
import json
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
    parser.add_argument(
        "--roles", help="only these role searches, separated by |, e.g. 'Data Scientist|AI Engineer'"
    )
    parser.add_argument(
        "--json", action="store_true", help="end with one JSON summary line (used by app.workday_lane)"
    )
    args = parser.parse_args(argv)

    enable_workday_pacing()
    roles = resolve_roles_for_scraper(args.scraper)
    if args.roles:
        roles = [r.strip() for r in args.roles.split("|") if r.strip()]
    result = fetch_scraper_output(
        args.scraper,
        roles,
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

    status = "dry-run"
    if not args.dry_run:
        status = record_scraper_result(result)
        print("recorded run for {}".format(args.scraper))
    if args.json:
        print(json.dumps(summarize(args.scraper, roles, result, jobs, status)))
    return 0


def summarize(scraper, roles, result, jobs, status):
    """One-line summary for the Workday lane."""
    errors = result.get("error_lines") or []
    refused = any("429" in line or "Too Many Requests" in line for line in errors)
    return {
        "scraper": scraper,
        "roles": list(roles),
        "status": status,
        "jobs": jobs,
        "errors": len(errors),
        "rate_limited": refused,
        "crash": result.get("crash"),
    }


if __name__ == "__main__":
    raise SystemExit(main())
