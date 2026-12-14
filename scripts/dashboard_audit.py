"""Audit the deployed dashboard's scraper status and error clusters.

The dashboard's System Logs -> Scraper Runs tab is powered by
``GET /api/stats/scraper-runs``. This script logs in with the admin account,
fetches the same data, and groups the error messages so a daily run can fix
root causes instead of opening hundreds of rows one by one.

Credentials are read from a local env file (default
``~/.job_tracker/dashboard.env``) so they never have to be committed:

    JOB_TRACKER_DASHBOARD_URL=http://170.9.227.112
    JOB_TRACKER_DASHBOARD_EMAIL=you@example.com
    JOB_TRACKER_DASHBOARD_PASSWORD=...

Examples:
    python scripts/dashboard_audit.py --summary
    python scripts/dashboard_audit.py --status partial,failure --json-out audit.json
    python scripts/dashboard_audit.py --strict --csv-out problems.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

import requests

DEFAULT_BASE_URL = "http://170.9.227.112"
DEFAULT_ENV_FILE = Path.home() / ".job_tracker" / "dashboard.env"
PROBLEM_STATUSES = ("partial", "failure", "interrupted", "unavailable", "skipped")

CLUSTERS = (
    ("proxy_skipped", ("request(s) skipped", "request skipped")),
    ("429_rate_limit", ("429", "too many requests")),
    ("worker_restart_limit", ("pool restart limit exceeded",)),
    ("worker_crash", ("brokenprocesspool", "worker failed", "process in the process pool")),
    ("workday_520", ("520", "cloudflare")),
    ("endpoint_missing", ("404", "410", "not found")),
    ("timeout", ("timeout", "timed out", "readtimeout", "connecttimeout")),
    ("tls", ("ssl", "certificate_verify_failed", "certificate has expired")),
    ("auth", ("401", "403", "unauthorized", "forbidden")),
    ("upstream_5xx", ("500", "502", "503", "504", "internal server error", "bad gateway")),
    ("parse", ("jsondecode", "expecting value", "keyerror", "attributeerror", "indexerror")),
    ("connection", ("connection", "max retries exceeded", "name resolution", "getaddrinfo")),
)


def load_env_file(path: str | Path | None) -> dict[str, str]:
    """Read simple KEY=VALUE lines without requiring python-dotenv."""
    if not path:
        return {}
    target = Path(path).expanduser()
    if not target.exists():
        return {}

    values: dict[str, str] = {}
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key:
            values[key] = value
    return values


def setting(args, name: str, env_name: str, default: str | None = None) -> str | None:
    """CLI value first, then process env, then the local env file."""
    value = getattr(args, name, None)
    if value:
        return value
    if os.getenv(env_name):
        return os.getenv(env_name)
    return args.env.get(env_name, default)


def login(base_url: str, email: str, password: str) -> str:
    """Return a bearer token, or raise with a short reason."""
    response = requests.post(
        f"{base_url.rstrip('/')}/api/auth/login/json",
        json={"email": email, "password": password},
        timeout=30,
    )
    if response.status_code != 200:
        raise RuntimeError(f"login failed ({response.status_code}): {response.text[:200]}")
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("login response did not include an access_token")
    return token


def fetch_json(base_url: str, path: str, token: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.get(f"{base_url.rstrip('/')}{path}", headers=headers, timeout=60)
    response.raise_for_status()
    return response.json()


def classify_error(message: str | None) -> str:
    """Map a dashboard error message to a stable root-cause bucket."""
    text = (message or "").lower()
    if not text:
        return "no_error"
    for cluster, needles in CLUSTERS:
        if any(needle in text for needle in needles):
            return cluster
    if "returned 0 jobs" in text and "error line" not in text:
        return "empty"
    return "other"


def first_error_line(message: str | None) -> str:
    text = (message or "").strip()
    if not text:
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    # The classifier prefixes "Returned 0 jobs; N error line(s):" on its own line.
    for line in lines:
        if line.lower().startswith(("error ", "traceback", "httperror", "requests.")):
            return line[:300]
    return lines[-1][:300]


def summarize(scrapers: list[dict]) -> dict:
    """Build status, cluster, and per-scraper summaries."""
    statuses = Counter(item.get("status") or "unknown" for item in scrapers)
    clusters = Counter()
    problems = []
    for item in scrapers:
        status = item.get("status") or "unknown"
        message = item.get("error_message")
        cluster = classify_error(message) if status in PROBLEM_STATUSES else "no_error"
        if status in PROBLEM_STATUSES:
            clusters[cluster] += 1
            problems.append({
                "scraper_name": item.get("scraper_name"),
                "company": item.get("company"),
                "status": status,
                "cluster": cluster,
                "jobs_added": item.get("jobs_added") or 0,
                "jobs_updated": item.get("jobs_updated") or 0,
                "end_time": item.get("end_time"),
                "error_head": first_error_line(message),
            })
    return {
        "statuses": dict(statuses),
        "clusters": dict(clusters),
        "problems": problems,
    }


def write_csv(path: str | Path, rows: list[dict]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "scraper_name", "company", "status", "cluster",
        "jobs_added", "jobs_updated", "end_time", "error_head",
    ]
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: str | Path, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--email")
    parser.add_argument("--password")
    parser.add_argument("--env-file", default=str(DEFAULT_ENV_FILE))
    parser.add_argument("--status", default=",".join(PROBLEM_STATUSES),
                        help="Comma-separated statuses to report, or 'all'")
    parser.add_argument("--scraper", help="Only this scraper name")
    parser.add_argument("--show-errors", type=int, default=5)
    parser.add_argument("--json-out")
    parser.add_argument("--csv-out")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--no-login", action="store_true",
                        help="Use the public status endpoint without credentials")
    parser.add_argument("--strict", action="store_true",
                        help="Exit 1 when any partial/failure remains")
    args = parser.parse_args(argv)

    args.env = load_env_file(args.env_file)
    base_url = setting(args, "base_url", "JOB_TRACKER_DASHBOARD_URL", DEFAULT_BASE_URL)
    email = setting(args, "email", "JOB_TRACKER_DASHBOARD_EMAIL")
    password = setting(args, "password", "JOB_TRACKER_DASHBOARD_PASSWORD")

    token = None
    me = {}
    if not args.no_login:
        if not email or not password:
            print(
                f"Missing dashboard credentials. Create {args.env_file} with "
                "JOB_TRACKER_DASHBOARD_EMAIL and JOB_TRACKER_DASHBOARD_PASSWORD.",
                file=sys.stderr,
            )
            return 2
        try:
            token = login(base_url, email, password)
            me = fetch_json(base_url, "/api/auth/me", token)
        except Exception as exc:
            print(f"Dashboard login failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    try:
        data = fetch_json(base_url, "/api/stats/scraper-runs", token)
    except Exception as exc:
        print(f"Could not fetch scraper status: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if data.get("error"):
        print(f"Dashboard returned an error: {data['error']}", file=sys.stderr)
        return 2

    scrapers = data.get("scrapers") or []
    if args.scraper:
        scrapers = [item for item in scrapers if item.get("scraper_name") == args.scraper]
    if args.status != "all":
        wanted = {item.strip() for item in args.status.split(",") if item.strip()}
        scrapers = [item for item in scrapers if item.get("status") in wanted]

    summary = summarize(scrapers)
    payload = {
        "base_url": base_url,
        "logged_in_as": me.get("email"),
        "role": me.get("role"),
        "dashboard_summary": data.get("summary", {}),
        "selected_status": args.status,
        "selected_scraper": args.scraper,
        **summary,
    }

    if args.json_out:
        write_json(args.json_out, payload)

    if args.csv_out:
        write_csv(args.csv_out, summary["problems"])

    print(f"Dashboard: {base_url}")
    if me:
        print(f"Logged in as: {me.get('email')} ({me.get('role') or 'user'})")
    else:
        print("Login: skipped (public endpoint)")
    print("Status counts: " + ", ".join(
        f"{key}={value}" for key, value in sorted(summary["statuses"].items())
    ))
    if summary["clusters"]:
        print("Error clusters: " + ", ".join(
            f"{key}={value}" for key, value in sorted(
                summary["clusters"].items(), key=lambda item: (-item[1], item[0])
            )
        ))
    else:
        print("Error clusters: none in the selected statuses")

    problems = sorted(
        summary["problems"],
        key=lambda item: (item["cluster"], item["scraper_name"] or ""),
    )
    if problems and args.show_errors:
        print("\nFirst errors by cluster:")
        shown = Counter()
        for item in problems:
            cluster = item["cluster"]
            if shown[cluster] >= args.show_errors:
                continue
            shown[cluster] += 1
            print(
                f"  [{cluster}] {item['scraper_name']} ({item['status']}): "
                f"{item['error_head'] or 'no message'}"
            )

    if args.strict and any(
        item.get("status") in ("partial", "failure", "skipped") for item in scrapers
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
