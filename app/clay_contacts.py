"""
Fill the Contacts column of the sheet's Outreach tab from a Clay table export.

When Clay finds people for the jobs the fast watcher sent it, export that
table as CSV and run:

    python -m app.clay_contacts --csv clay-export.csv --dry-run   # show what would be written
    python -m app.clay_contacts --csv clay-export.csv             # write it

Each row of the export is one person, or one job with people in it. Rows are
grouped by the job link (the ``sheet_match_url`` the watcher sent, or
``job_url``) and written with the sheet connector's ``contacts`` action, which
fills the Contacts column of that job's Outreach row and changes nothing else.
Nothing is sent to anyone: the contacts are for you to reach out to yourself.

Columns are found by their headers (name, title, LinkedIn, email); pass
``--url-col``, ``--name-col`` and so on when your table names them differently.
The connector URL and key come from the same settings as the watcher
(``SHEET_CONNECTOR_URL``, ``SHEET_CONNECTOR_KEY`` in ~/.job_tracker/alerts.env).
"""
import argparse
import csv
import re
import sys
from collections import OrderedDict
from typing import Dict, Iterable, List, Optional

import requests

from app.alerts import AlertConfig
from app.fast_watch import call_connector

HEADER_HINTS = {
    "url": (r"^sheet[_ ]?match[_ ]?url$", r"^job[_ ]?url$", r"job.*(link|url)", r"posting.*(link|url)"),
    "name": (r"^full[_ ]?name$", r"^name$", r"person.*name", r"contact.*name"),
    "first": (r"^first[_ ]?name$",),
    "last": (r"^last[_ ]?name$",),
    "title": (r"^(job[_ ]?)?title$", r"^headline$", r"person.*title", r"^role$"),
    "linkedin": (r"linkedin",),
    "email": (r"e-?mail",),
}
MAX_PER_JOB = 8


def find_columns(headers: List[str], overrides: Optional[Dict[str, str]] = None) -> Dict[str, Optional[str]]:
    """Map each field to a header, by the override if given, else by the first matching hint."""
    overrides = {k: v for k, v in (overrides or {}).items() if v}
    found: Dict[str, Optional[str]] = {}
    taken = set()
    for field in ("url", "name", "first", "last", "linkedin", "email", "title"):
        if field in overrides:
            found[field] = overrides[field] if overrides[field] in headers else None
            continue
        found[field] = None
        for hint in HEADER_HINTS[field]:
            for header in headers:
                if header not in taken and re.search(hint, header.strip(), re.I):
                    # a job-title column next to a job-url column is the posting's title, not the person's
                    if field == "title" and re.search(r"^job[_ ]?title$", header.strip(), re.I) and \
                            any(re.search(r"person|contact|people", h, re.I) for h in headers):
                        continue
                    found[field] = header
                    break
            if found[field]:
                taken.add(found[field])
                break
    return found


def person_line(row: Dict[str, str], cols: Dict[str, Optional[str]]) -> str:
    def get(field):
        col = cols.get(field)
        return (row.get(col) or "").strip() if col else ""

    name = get("name") or " ".join(p for p in (get("first"), get("last")) if p)
    parts = [name, get("title"), get("linkedin"), get("email")]
    return " | ".join(p for p in parts if p)


def group_contacts(rows: Iterable[Dict[str, str]], cols: Dict[str, Optional[str]]) -> "OrderedDict[str, List[str]]":
    """Job link -> distinct contact lines, in file order, at most MAX_PER_JOB each."""
    jobs: "OrderedDict[str, List[str]]" = OrderedDict()
    for row in rows:
        url = (row.get(cols["url"]) or "").strip() if cols.get("url") else ""
        if not re.match(r"^https?://", url):
            continue
        line = person_line(row, cols)
        if not line:
            continue
        people = jobs.setdefault(url, [])
        if line not in people and len(people) < MAX_PER_JOB:
            people.append(line)
    return jobs


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Write contacts from a Clay CSV export into the sheet's Outreach tab")
    parser.add_argument("--csv", required=True, help="the Clay table exported as CSV")
    parser.add_argument("--dry-run", action="store_true", help="print what would be written; write nothing")
    for field in ("url", "name", "title", "linkedin", "email"):
        parser.add_argument(f"--{field}-col", default="", help=f"header of the {field} column")
    args = parser.parse_args(list(argv) if argv is not None else None)

    with open(args.csv, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        cols = find_columns(headers, {f: getattr(args, f"{f}_col") for f in ("url", "name", "title", "linkedin", "email")})
        if not cols["url"]:
            print(f"No job link column found in {headers}; pass --url-col")
            return 2
        if not (cols["name"] or cols["first"] or cols["linkedin"] or cols["email"]):
            print(f"No person columns found in {headers}; pass --name-col or --linkedin-col")
            return 2
        jobs = group_contacts(reader, cols)

    print("Columns: " + ", ".join(f"{k}={v}" for k, v in cols.items() if v))
    if not jobs:
        print("No rows with a job link and a person.")
        return 0
    config = AlertConfig.load()
    url, key = config.get("SHEET_CONNECTOR_URL"), config.get("SHEET_CONNECTOR_KEY")
    if not args.dry_run and not (url and key):
        print("SHEET_CONNECTOR_URL and SHEET_CONNECTOR_KEY are not set (see docs/fast_watch.md)")
        return 2
    counts = {"updated": 0, "no-row": 0, "failed": 0}
    for job_url, people in jobs.items():
        if args.dry_run:
            print(f"{job_url}\n  " + "\n  ".join(people))
            continue
        try:
            answer = call_connector("contacts", {"url": job_url, "contacts": "\n".join(people)}, url, key, requests)
            status = answer.get("status", "updated")
            counts[status if status in counts else "updated"] += 1
            if status == "no-row":
                print(f"no Outreach row for {job_url}")
        except Exception as exc:
            counts["failed"] += 1
            print(f"failed for {job_url}: {exc}")
    if args.dry_run:
        print(f"{len(jobs)} jobs, nothing written (dry run)")
    else:
        print(f"{counts['updated']} rows updated, {counts['no-row']} jobs without an Outreach row, {counts['failed']} failed")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
