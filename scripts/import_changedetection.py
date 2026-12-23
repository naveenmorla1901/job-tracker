"""Add jobs that changedetection.io found to the tracker (see app/changedetection_feed.py).

    python scripts/import_changedetection.py --dry-run   # read and print, write nothing
    python scripts/import_changedetection.py             # add the new jobs
    python scripts/import_changedetection.py --errors    # failing watches by cause

Reads CHANGEDETECTION_API_KEY (and optionally CHANGEDETECTION_URL) from the
environment or ~/.job_tracker/changedetection.env. Never prints the key.
Exit code 0 on success, 1 when changedetection can't be read, 2 on bad settings.
"""
import argparse
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.changedetection_feed import (  # noqa: E402
    DEFAULT_DAYS,
    ChangeDetectionClient,
    add_candidates,
    load_settings,
    read_candidates,
    summarize_errors,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="read and print, write nothing")
    parser.add_argument("--errors", action="store_true", help="group failing watches by cause and stop")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS,
                        help=f"only postings this many days old or newer (default {DEFAULT_DAYS})")
    parser.add_argument("--show", type=int, default=15, help="how many jobs or watch names to list")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    # app.db.database logs its URL (with the password) at INFO; keep it quiet.
    logging.getLogger("job_tracker.database").setLevel(logging.WARNING)

    url, key = load_settings()
    if not key:
        print("CHANGEDETECTION_API_KEY is not set (environment or ~/.job_tracker/changedetection.env)")
        return 2
    client = ChangeDetectionClient(url, key)

    if args.errors:
        try:
            watches = client.watches()
        except Exception as exc:
            print(f"Could not read changedetection at {url}: {exc}")
            return 1
        groups = summarize_errors(watches)
        total = sum(len(v) for v in groups.values())
        print(f"{total} Workday watches with an error, of {len(watches)} watches")
        for bucket, names in groups.items():
            shown = ", ".join(sorted(names)[:args.show])
            more = f" (+{len(names) - args.show} more)" if len(names) > args.show else ""
            print(f"  {len(names):4d}  {bucket}: {shown}{more}")
        return 0

    try:
        result = read_candidates(client, days=args.days)
    except Exception as exc:
        print(f"Could not read changedetection at {url}: {exc}")
        return 1

    print(f"watches {result.watches}, Workday {result.workday_watches}, paused {result.paused}, "
          f"no snapshot yet {result.no_snapshot}, unreadable {result.unreadable}, "
          f"postings read {result.postings}, DS/ML/AI within {args.days} days {len(result.candidates)}")
    for problem in result.problems[:args.show]:
        print(f"  problem: {problem}")

    from app.db.database import SessionLocal

    db = SessionLocal()
    try:
        counts = add_candidates(db, result.candidates, dry_run=args.dry_run)
    finally:
        db.close()
    label = "would add" if args.dry_run else "added"
    print(f"{label} {counts.get('added', 0)}, already in tracker {counts.get('already in tracker', 0)}"
          + (f", write failed {counts['skipped (write failed)']}" if counts.get("skipped (write failed)") else ""))
    if args.dry_run:
        for candidate in result.candidates[:args.show]:
            job = candidate.job
            print(f"  {candidate.company} | {job['job_title']} | {job['location']} | {job['date_posted']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
