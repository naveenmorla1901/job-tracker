"""Add DS / ML / AI jobs from sources the scrapers don't cover (see app/discovery_feed.py).

    python scripts/import_discovery.py --dry-run --measure     # numbers only, writes nothing
    python scripts/import_discovery.py                         # add the new jobs
    python scripts/import_discovery.py --sources hn,workable   # only some sources
    python scripts/import_discovery.py --dry-run --full        # every board once (first measure)

Writes jobs only to the tracker's own database, tagged in raw_data.found_by.
--csv PATH also writes the new jobs in the Fresh Jobs sheet columns.
Exit code 0 on success, 1 when no source could be read.
"""
import argparse
import csv
import fcntl
import logging
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import discovery_feed as d  # noqa: E402
from app.job_sources import SOURCE_ATS_SWEEP, SOURCE_HN, SOURCE_OPEN_FEED, SOURCE_WORKABLE  # noqa: E402

ALL = (SOURCE_ATS_SWEEP, SOURCE_HN, SOURCE_WORKABLE, SOURCE_OPEN_FEED)


def print_measure(result, counts=None):
    print("source       checked  postings  DS/ML/AI US fresh  <24h  Columbus  remote")
    for name in ALL:
        if name not in result.stats:
            continue
        s = result.stats[name]
        print(f"{name:12} {s.checked:8} {s.postings:9} {s.kept:18} {s.within_24h:5} {s.columbus:9} {s.remote:7}")
        if s.errors:
            print("   errors: " + ", ".join(f"{k} {v}" for k, v in s.errors.most_common(8)))
        if s.dropped:
            print("   dropped: " + ", ".join(f"{k} {v}" for k, v in s.dropped.most_common(6)))
    if result.plan_notes:
        print("boards: " + ", ".join(f"{k} {v}" for k, v in result.plan_notes.most_common()))
    for problem in result.problems[:10]:
        print("problem: " + problem)
    if counts is not None:
        by_source = counts.pop("_by_source", {})
        print("not in tracker yet: " + ", ".join(f"{k} {v}" for k, v in sorted(by_source.items())))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true", help="read and print, write nothing (state is still saved)")
    p.add_argument("--measure", action="store_true", help="print counts per source")
    p.add_argument("--sources", default=",".join(ALL), help="comma list: " + ",".join(ALL))
    p.add_argument("--days", type=float, default=d.DEFAULT_DAYS, help="board posting age limit in days")
    p.add_argument("--hn-days", type=float, default=d.HN_DAYS)
    p.add_argument("--workers", type=int, default=d.DEFAULT_WORKERS)
    p.add_argument("--max-cold", type=int, default=d.DEFAULT_MAX_COLD, help="cold boards per run")
    p.add_argument("--cold-hours", type=float, default=d.DEFAULT_COLD_HOURS)
    p.add_argument("--full", action="store_true", help="check every board this run")
    p.add_argument("--limit", type=int, help="check at most this many boards (testing)")
    p.add_argument("--max-minutes", type=float, default=50, help="stop starting new board checks after this")
    p.add_argument("--csv", help="also write new jobs to this CSV (Fresh Jobs columns)")
    p.add_argument("--show", type=int, default=20)
    p.add_argument("--no-db", action="store_true", help="skip the tracker database (counts only)")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("job_tracker.database").setLevel(logging.WARNING)

    d.HOME.mkdir(parents=True, exist_ok=True)
    lock = open(d.HOME / "discovery.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another discovery run is still going; skipping this one")
        return 0

    wanted = [s.strip() for s in args.sources.split(",") if s.strip()]
    now = d.utcnow()
    http = d.Http()
    result = d.DiscoveryResult()
    state = d.SweepState.load()
    deadline = time.time() + args.max_minutes * 60
    if SOURCE_HN in wanted:
        try:
            d.run_hn(http, result, now, days=args.hn_days)
        except Exception as exc:
            result.problems.append(f"hn failed: {exc}")
    if SOURCE_WORKABLE in wanted:
        try:
            d.run_workable(http, result, now, days=args.days)
        except Exception as exc:
            result.problems.append(f"workable failed: {exc}")
    if SOURCE_OPEN_FEED in wanted:
        try:
            d.run_open_feed(http, result, state, now, days=args.days, force=args.full)
        except Exception as exc:
            result.problems.append(f"open_feed failed: {exc}")
    if SOURCE_ATS_SWEEP in wanted:
        try:
            d.run_sweep(http, result, state, now, days=args.days, workers=args.workers,
                        cold_hours=args.cold_hours, max_cold=args.max_cold, full=args.full,
                        limit=args.limit, deadline=deadline)
        finally:
            state.save()

    candidates = d.dedupe_candidates(result.candidates)
    read_any = any(s.checked for s in result.stats.values())
    new = []
    counts = None
    if not args.no_db:
        from app.db.database import SessionLocal

        db = SessionLocal()
        try:
            counts = d.add_candidates(db, candidates, dry_run=args.dry_run, now=now, on_new=new.append)
        finally:
            db.close()
    else:
        new = candidates
    if args.measure:
        by = {}
        for c in new:
            by[c.posting["source"]] = by.get(c.posting["source"], 0) + 1
        if counts is None:
            from collections import Counter
            counts = Counter()
        counts["_by_source"] = by
        print_measure(result, counts)
    label = "would add" if args.dry_run else "added"
    if counts is not None and not args.no_db:
        print(f"{label} {counts.get('added', 0)}, already in tracker {counts.get('already in tracker', 0)}"
              + (f", write failed {counts['skipped (write failed)']}" if counts.get("skipped (write failed)") else ""))
    for c in sorted(new, key=lambda c: c.posting["posted"], reverse=True)[:args.show]:
        print(f"  {c.posting['posted']:%m-%d %H:%M} {c.posting['source']:9} {c.company[:28]:28} | "
              f"{c.job['job_title'][:60]} | {c.job['location'][:40]}")
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(d.FRESH_JOBS_HEADER)
            for c in new:
                w.writerow(d.fresh_jobs_row(c, now))
        print(f"wrote {len(new)} rows to {args.csv}")
    return 0 if read_any else 1


if __name__ == "__main__":
    sys.exit(main())
