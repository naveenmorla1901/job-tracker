"""Run one scraper on the deployed host and record its result.

The manual "Kick scraper cycle" workflow uses this to verify a repair in
production without waiting for the hourly cycle.

    python scripts/run_one_scraper.py abbott
    python scripts/run_one_scraper.py abbott --dry-run
"""

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.scheduler.jobs import (  # noqa: E402
    fetch_scraper_output,
    known_jobs_for_scraper,
    record_scraper_result,
    resolve_roles_for_scraper,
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
