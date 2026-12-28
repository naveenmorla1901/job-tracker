"""Read-only: how many stored jobs each Dec 27 fix would change (prints counts only).

    venv/bin/python scripts/measure_fresh_fixes.py --old-root /home/ubuntu/job-tracker

Run from a copy of the fix branch; --old-root is the deployed copy, whose
app/job_signals.py is the "before". Reads the jobs table, writes nothing.
"""
import argparse
import importlib.util
import os
import sys
from collections import Counter
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BAMBOOHR_COMPANIES = ("Aicadium", "Intellinetics", "Niobium Microsystems", "Northwoods",
                      "Smith", "Worthwhile")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--old-root", required=True)
    p.add_argument("--days", type=int, default=7, help="look at jobs posted in this many days")
    args = p.parse_args(argv)

    from app.db.database import SessionLocal
    from app.db.models import Job
    from app.job_dedupe import dupe_keys
    from app.job_signals import classify_location as new_loc
    from app.role_families import DEFAULT_FAMILIES, classify_family

    old_loc = _load(os.path.join(args.old_root, "app", "job_signals.py"), "old_job_signals").classify_location
    now = datetime.utcnow()
    db = SessionLocal()
    try:
        rows = db.query(Job.job_id, Job.company, Job.job_title, Job.location, Job.job_url,
                        Job.date_posted, Job.first_seen).filter(
            Job.is_active == True, Job.date_posted >= now - timedelta(days=args.days)  # noqa: E712
        ).order_by(Job.date_posted.desc(), Job.first_seen.desc()).all()
        future = db.query(Job).filter(Job.is_active == True,  # noqa: E712
                                      Job.date_posted > now + timedelta(days=1)).count()
    finally:
        db.close()

    target = [r for r in rows if any(f in DEFAULT_FAMILIES for f in classify_family(r.job_title))]
    print(f"active jobs posted in the last {args.days} days: {len(rows)}, DS/ML/AI titles: {len(target)}")

    bamboo = [r for r in rows if r.company in BAMBOOHR_COMPANIES]
    stale = [r for r in bamboo if r.first_seen and r.first_seen < now - timedelta(days=3)]
    print(f"1 BambooHR: {len(bamboo)} rows dated in the window, {len(stale)} first seen over 3 days ago "
          f"(shown as fresh but old); DS/ML/AI among them: "
          f"{sum(1 for r in stale if any(f in DEFAULT_FAMILIES for f in classify_family(r.job_title)))}")

    print(f"2 future dates: {future} active rows dated more than a day ahead")

    links, postings, dupes = {}, {}, []
    for r in target:
        link, posting = dupe_keys(r.job_url, r.company, r.job_title, r.location, r.date_posted)
        if link and link in links:
            dupes.append(("link", links[link], r))
            continue
        if posting and posting in postings:
            dupes.append(("posting", postings[posting], r))
            continue
        if link:
            links[link] = r
        if posting:
            postings[posting] = r
    by_link = sum(1 for kind, _, _ in dupes if kind == "link")
    print(f"3 duplicates: {len(dupes)} DS/ML/AI rows would be hidden: {by_link} same link, "
          f"{len(dupes) - by_link} same company+title+place+day")
    for kind, kept, hidden in dupes[:6]:
        print(f"   [{kind}] {kept.company[:25]} | {kept.job_title[:40]} | {(kept.location or '')[:25]}")
        print(f"     kept   {(kept.job_url or '')[:110]}")
        print(f"     hidden {(hidden.job_url or '')[:110]}")

    moves = Counter()
    examples = {}
    for r in target:
        before, after = old_loc(r.location), new_loc(r.location)
        if before != after:
            moves[(before, after)] += 1
            examples.setdefault((before, after), []).append(r.location)
    print(f"4 locations: {sum(moves.values())} DS/ML/AI rows change class")
    for (before, after), n in moves.most_common():
        sample = "; ".join(sorted(set(examples[(before, after)]))[:5])
        print(f"   {before} -> {after}: {n}  e.g. {sample[:150]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
