"""Track scraper repair progress between runs.

This ledger is local state, not a report. It lives under
``daily_reports/scraper_repair/ledger.json`` (gitignored) and records which
scrapers are pending, in progress, fixed, blocked, or skipped. A later run can
call ``next`` to resume exactly where the previous run stopped instead of
re-auditing from scratch.

Examples:
    python scripts/scraper_repair_state.py sync --audit audit.json
    python scripts/scraper_repair_state.py next
    python scripts/scraper_repair_state.py claim abbott
    python scripts/scraper_repair_state.py finish abbott --status fixed \
        --commit 1a2b3c4 --deployed --verified success \
        --note "Workday site moved from wd1 to wd5"
    python scripts/scraper_repair_state.py show
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_LEDGER = (
    Path(__file__).resolve().parent.parent
    / "daily_reports"
    / "scraper_repair"
    / "ledger.json"
)

STATUSES = ("pending", "in_progress", "fixed", "blocked", "skipped")
FINISH_STATUSES = ("fixed", "blocked", "skipped")
SEVERITY = {"failure": 0, "unavailable": 1, "interrupted": 2, "partial": 3}
MAX_ATTEMPTS = 3


def now() -> str:
    """UTC timestamp with a stable, second-resolution format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_state(dashboard: str | None = None) -> dict:
    """Return an empty ledger."""
    stamp = now()
    return {
        "version": 1,
        "created_at": stamp,
        "updated_at": stamp,
        "dashboard": dashboard,
        "scrapers": {},
    }


def load(path: str | Path) -> dict:
    """Load a ledger, or return an empty one when the file does not exist."""
    path = Path(path)
    if not path.exists():
        return new_state()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("scrapers"), dict):
        raise ValueError(f"{path} is not a scraper repair ledger")
    data.setdefault("version", 1)
    return data


def save(path: str | Path, state: dict) -> None:
    """Write the ledger atomically so a crash cannot corrupt progress."""
    path = Path(path)
    state["updated_at"] = now()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def new_entry(
    name: str,
    company: str | None = None,
    severity: str | None = None,
    cluster: str | None = None,
    error: str | None = None,
) -> dict:
    """Return one scraper record in its initial pending state."""
    stamp = now()
    return {
        "scraper": name,
        "company": company or name,
        "status": "pending",
        "severity": severity or "failure",
        "cluster": cluster or "other",
        "error": error or "",
        "attempts": 0,
        "regressions": 0,
        "first_seen": stamp,
        "last_seen": stamp,
        "claimed_at": None,
        "finished_at": None,
        "commit": None,
        "deployed": False,
        "verification": None,
        "diagnosis": None,
        "note": None,
    }


def sync(state: dict, audit: dict, dashboard: str | None = None) -> dict:
    """Merge one ``dashboard_audit.py`` payload into the ledger.

    New problems become ``pending``. Existing progress is kept, except that a
    scraper previously marked ``fixed`` is reopened when it fails again.
    """
    if dashboard:
        state["dashboard"] = dashboard
    problems = audit.get("problems") or []
    added = updated = regressed = 0
    stamp = now()

    for problem in problems:
        name = (problem.get("scraper_name") or "").strip()
        if not name:
            continue
        entry = state["scrapers"].get(name)
        if entry is None:
            entry = new_entry(name)
            state["scrapers"][name] = entry
            added += 1
        else:
            updated += 1

        entry["company"] = problem.get("company") or entry.get("company")
        entry["severity"] = problem.get("status") or entry.get("severity")
        entry["cluster"] = problem.get("cluster") or entry.get("cluster")
        entry["error"] = problem.get("error_head") or entry.get("error")
        entry["last_seen"] = stamp

        if entry.get("status") == "fixed":
            entry["status"] = "pending"
            entry["regressions"] = int(entry.get("regressions") or 0) + 1
            entry["deployed"] = False
            entry["finished_at"] = None
            regressed += 1

    return {
        "added": added,
        "updated": updated,
        "regressed": regressed,
        "problems": len(problems),
    }


def next_entry(state: dict) -> dict | None:
    """Pick the one scraper to work on next."""
    candidates = [
        entry
        for entry in state["scrapers"].values()
        if entry.get("status") in ("in_progress", "pending")
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda entry: (
            0 if entry.get("status") == "in_progress" else 1,
            SEVERITY.get(entry.get("severity"), 9),
            int(entry.get("attempts") or 0),
            entry.get("scraper") or "",
        ),
    )


def claim(state: dict, name: str) -> dict:
    """Mark a scraper as being worked on and count a new attempt."""
    entry = state["scrapers"].get(name)
    if entry is None:
        raise KeyError(name)
    if entry.get("status") == "in_progress":
        entry["claimed_at"] = now()
        return entry
    if entry.get("status") == "fixed":
        raise ValueError(f"{name} is already fixed; use reopen to retry")
    if entry.get("status") in ("blocked", "skipped"):
        raise ValueError(f"{name} is {entry.get('status')}; use reopen first")

    attempts = int(entry.get("attempts") or 0)
    if attempts >= MAX_ATTEMPTS:
        raise ValueError(
            f"{name} already used {attempts} attempts; mark it blocked or "
            "reopen it with new evidence"
        )

    entry["status"] = "in_progress"
    entry["attempts"] = attempts + 1
    entry["claimed_at"] = now()
    entry["finished_at"] = None
    return entry


def finish(
    state: dict,
    name: str,
    status: str,
    commit: str | None = None,
    note: str | None = None,
    deployed: bool = False,
    verified: str | None = None,
    diagnosis: str | None = None,
) -> dict:
    """Record the outcome of one repair."""
    if status not in FINISH_STATUSES:
        raise ValueError(f"status must be one of {', '.join(FINISH_STATUSES)}")
    entry = state["scrapers"].get(name)
    if entry is None:
        raise KeyError(name)
    if status == "fixed":
        if not commit:
            raise ValueError("status=fixed requires --commit")
        if not deployed:
            raise ValueError("status=fixed requires --deployed")

    entry["status"] = status
    entry["commit"] = commit or entry.get("commit")
    entry["deployed"] = bool(deployed)
    entry["verification"] = verified or entry.get("verification")
    entry["diagnosis"] = diagnosis or entry.get("diagnosis")
    entry["note"] = note or entry.get("note")
    entry["finished_at"] = now()
    return entry


def reopen(state: dict, name: str, note: str | None = None) -> dict:
    """Put a blocked, skipped, or fixed scraper back in the queue."""
    entry = state["scrapers"].get(name)
    if entry is None:
        raise KeyError(name)
    entry["status"] = "pending"
    entry["deployed"] = False
    entry["finished_at"] = None
    if note:
        entry["note"] = note
    return entry


def summary(state: dict) -> dict:
    """Count entries by status and return the open entries."""
    counts = {status: 0 for status in STATUSES}
    for entry in state["scrapers"].values():
        status = entry.get("status") or "pending"
        counts[status] = counts.get(status, 0) + 1
    return {"counts": counts, "next": next_entry(state)}


def _print_show(state: dict, show_all: bool) -> None:
    counts = summary(state)["counts"]
    print(
        "Ledger: "
        + ", ".join(f"{status}={counts.get(status, 0)}" for status in STATUSES)
    )
    rows = list(state["scrapers"].values())
    if not show_all:
        rows = [row for row in rows if row.get("status") in ("in_progress", "pending")]
    rows.sort(
        key=lambda entry: (
            STATUSES.index(entry.get("status") or "pending"),
            SEVERITY.get(entry.get("severity"), 9),
            entry.get("scraper") or "",
        )
    )
    if not rows:
        print("Nothing open.")
        return
    header = f"{'status':<12} {'severity':<12} {'scraper':<24} {'attempts':>8}  cluster"
    print(header)
    print("-" * len(header))
    for entry in rows:
        print(
            f"{entry.get('status', ''):<12} "
            f"{entry.get('severity', ''):<12} "
            f"{entry.get('scraper', ''):<24} "
            f"{int(entry.get('attempts') or 0):>8}  "
            f"{entry.get('cluster', '')}"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    sub = parser.add_subparsers(dest="command", required=True)

    sync_parser = sub.add_parser("sync", help="merge a dashboard audit into the ledger")
    sync_parser.add_argument("--audit", required=True, help="dashboard_audit.py JSON")
    sync_parser.add_argument("--dashboard")

    sub.add_parser("next", help="print the next scraper to work on as JSON")

    claim_parser = sub.add_parser("claim", help="start work on one scraper")
    claim_parser.add_argument("scraper")

    finish_parser = sub.add_parser("finish", help="record the outcome of a repair")
    finish_parser.add_argument("scraper")
    finish_parser.add_argument("--status", required=True, choices=FINISH_STATUSES)
    finish_parser.add_argument("--commit")
    finish_parser.add_argument("--note")
    finish_parser.add_argument("--deployed", action="store_true")
    finish_parser.add_argument("--verified")
    finish_parser.add_argument("--diagnosis")

    reopen_parser = sub.add_parser("reopen", help="put a scraper back in the queue")
    reopen_parser.add_argument("scraper")
    reopen_parser.add_argument("--note")

    show_parser = sub.add_parser("show", help="print the ledger")
    show_parser.add_argument("--all", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    path = Path(args.ledger)
    try:
        state = load(path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Could not read {path}: {exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "sync":
            audit = json.loads(Path(args.audit).read_text(encoding="utf-8"))
            result = sync(state, audit, dashboard=args.dashboard)
            save(path, state)
            print(
                "Synced {problems} problem(s): added={added} updated={updated} "
                "regressed={regressed}".format(**result)
            )
        elif args.command == "next":
            entry = next_entry(state)
            if entry is None:
                print("No pending scrapers in the ledger.", file=sys.stderr)
                return 1
            print(json.dumps(entry, indent=2))
        elif args.command == "claim":
            entry = claim(state, args.scraper)
            save(path, state)
            print(
                f"Claimed {entry['scraper']} (attempt {entry['attempts']}/{MAX_ATTEMPTS})"
            )
        elif args.command == "finish":
            entry = finish(
                state,
                args.scraper,
                args.status,
                commit=args.commit,
                note=args.note,
                deployed=args.deployed,
                verified=args.verified,
                diagnosis=args.diagnosis,
            )
            save(path, state)
            print(f"{entry['scraper']} -> {entry['status']}")
        elif args.command == "reopen":
            entry = reopen(state, args.scraper, note=args.note)
            save(path, state)
            print(f"Reopened {entry['scraper']}")
        elif args.command == "show":
            _print_show(state, show_all=args.all)
    except KeyError as exc:
        print(
            f"Unknown scraper {exc.args[0]!r}; run sync with a fresh audit first",
            file=sys.stderr,
        )
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
