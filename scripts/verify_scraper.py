"""Run one scraper and print a verification summary as JSON.

This mirrors the scheduler's execution path closely enough for a daily smoke
test: it imports the scraper, starts a scraper run (Workday page cache and
retry budget), runs it for the requested roles/days, and classifies the result
as success / partial / empty / failure.

Examples:
    python scripts/verify_scraper.py choa --days 8 --check-urls 3
    python scripts/verify_scraper.py resmed --days 8 --full-roles
    python scripts/verify_scraper.py toyota --days 8 --json-out daily_reports/toyota.json
"""
from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

# Make `app` importable when this file is run directly.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SMOKE_ROLES = [
    "Data Scientist",
    "Data Analyst",
    "Machine Learning Engineer",
    "Data Engineer",
    "AI Engineer",
    "Generative AI Engineer",
    "Data Science",
    "Analytics Engineer",
]

# Mirrors app/scheduler/jobs.py::_init_scraper_role_maps. Kept here so the
# verifier does not need to import the DB/scheduler stack.
FULL_ROLES = [
    "Data Science",
    "Data Scientist python SQL",
    "Data Analyst",
    "Data Analyst visualization",
    "Machine Learning Engineer python SQL",
    "AI Engineer python SQL",
    "AI Research Engineer python",
    "Natural Language Processing Engineer AI python",
    "Computer Vision Engineer AI python",
    "Generative AI Engineer python",
    "SQL Developer",
    "LLM Engineer",
    "Prompt Engineer",
    "MLOps Engineer",
    "AI/ML Architect",
    "AI Infrastructure Engineer",
    "Data Engineer",
    "Generative AI Architect",
    "AI/LLM Researcher",
    "Foundation Model Engineer",
    "RAG Engineer",
    "AI Agent Engineer",
]

ERROR_RE = re.compile(r"\b(error|exception|traceback|failed|failure|429|520)\b", re.I)


def _date_summary(jobs: list[dict], days: int) -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    within = older = missing = 0
    for job in jobs:
        value = job.get("date_posted")
        if not value or str(value).upper() == "N/A":
            missing += 1
            continue
        try:
            parsed = datetime.fromisoformat(str(value)[:10]).date()
        except ValueError:
            missing += 1
            continue
        if parsed >= cutoff:
            within += 1
        else:
            older += 1
    return {"within_window": within, "older": older, "missing": missing}


def _check_urls(jobs: list[dict], limit: int) -> list[dict]:
    if limit <= 0:
        return []
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError as exc:
        return [{"error": f"URL checks unavailable: {exc}"}]

    checks = []
    seen = set()
    for job in jobs:
        url = job.get("job_url")
        if not url or url in seen:
            continue
        seen.add(url)
        check = {"url": url, "job_title": job.get("job_title")}
        try:
            response = requests.get(url, timeout=25)
            check["status_code"] = response.status_code
            soup = BeautifulSoup(response.text, "html.parser")
            title = soup.find("title")
            check["page_title"] = title.get_text(strip=True)[:200] if title else None
            check["ok"] = response.status_code == 200
        except Exception as exc:
            check["ok"] = False
            check["error"] = f"{type(exc).__name__}: {exc}"
        checks.append(check)
        if len(checks) >= limit:
            break
    return checks


def _load_scraper(name: str):
    module = importlib.import_module(f"app.scrapers.{name}")
    function = getattr(module, f"get_{name}_jobs", None)
    if function is None:
        raise AttributeError(f"app.scrapers.{name} has no get_{name}_jobs")
    return module, function


def _workday_board_check(module) -> dict | None:
    """Ask a Workday board how many postings it has, ignoring role filters.

    A scraper that returns zero jobs can be healthy: the board is live but has
    no fresh matching roles. A failed board check means the endpoint or site is
    wrong. Non-Workday scrapers return None.
    """
    api_url = getattr(module, "API_URL", None)
    if not api_url or "myworkdayjobs.com" not in api_url:
        return None

    base_url = getattr(module, "BASE_URL", api_url)
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Referer": base_url,
    }
    payload = {"appliedFacets": {}, "searchText": "", "limit": 1, "offset": 0}
    try:
        import requests

        response = requests.post(api_url, json=payload, headers=headers, timeout=30)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if response.status_code != 200:
        return {
            "ok": False,
            "status_code": response.status_code,
            "error": response.text[:200],
        }
    try:
        data = response.json()
    except ValueError:
        return {"ok": False, "error": "board check did not return JSON"}
    return {
        "ok": True,
        "total": data.get("total"),
        "sample_titles": [job.get("title") for job in data.get("jobPostings", [])[:1]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scraper", help="Scraper module name, e.g. choa")
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument("--roles", help="Comma-separated role search phrases")
    parser.add_argument("--full-roles", action="store_true", help="Use the scheduler's 22 roles")
    parser.add_argument("--check-urls", type=int, default=0, help="Verify up to N job URLs")
    parser.add_argument("--show-jobs", type=int, default=8, help="Include N sample jobs in JSON")
    parser.add_argument("--json-out")
    args = parser.parse_args(argv)

    if args.roles:
        roles = [role.strip() for role in args.roles.split(",") if role.strip()]
    elif args.full_roles:
        roles = list(FULL_ROLES)
    else:
        roles = list(SMOKE_ROLES)

    started = time.time()
    output = io.StringIO()
    crash = None
    jobs_data = {}
    module = None
    board_check = None

    try:
        from app.scrapers import begin_scraper_run, end_scraper_run

        module, function = _load_scraper(args.scraper)
        begin_scraper_run(args.days)
        try:
            with contextlib.redirect_stdout(output):
                jobs_data = function(roles=roles, days=args.days) or {}
        finally:
            end_scraper_run()
    except Exception as exc:
        crash = f"{type(exc).__name__}: {exc}"
        jobs_data = {}

    if module is not None:
        board_check = _workday_board_check(module)

    try:
        from app.job_window import filter_jobs_to_window

        jobs_data = filter_jobs_to_window(jobs_data, args.days)
    except Exception:
        # A window-filter failure should not hide the scraper result.
        pass

    flat_jobs = [
        job for items in jobs_data.values() if isinstance(items, list) for job in items
    ]
    ids = [job.get("job_id") for job in flat_jobs if job.get("job_id")]
    duplicates = sorted({job_id for job_id in ids if ids.count(job_id) > 1})
    error_lines = [
        line.strip() for line in output.getvalue().splitlines() if ERROR_RE.search(line)
    ]
    roles_with_jobs = {
        role: len(items) for role, items in jobs_data.items() if isinstance(items, list) and items
    }

    url_checks = _check_urls(flat_jobs, args.check_urls)
    bad_urls = [check for check in url_checks if check.get("ok") is False]

    if crash:
        status = "failure"
    elif flat_jobs and error_lines:
        status = "partial"
    elif flat_jobs and url_checks and len(bad_urls) == len(url_checks):
        status = "partial"
    elif flat_jobs:
        status = "success"
    elif error_lines:
        status = "failure"
    elif board_check and not board_check.get("ok"):
        status = "failure"
    else:
        status = "empty"

    payload = {
        "scraper": args.scraper,
        "status": status,
        "days": args.days,
        "roles": roles,
        "jobs": len(flat_jobs),
        "roles_with_jobs": roles_with_jobs,
        "duplicate_job_ids": duplicates,
        "date_summary": _date_summary(flat_jobs, args.days),
        "error_lines": error_lines[:20],
        "crash": crash,
        "board_check": board_check,
        "url_checks": url_checks,
        "samples": flat_jobs[: args.show_jobs],
        "duration_seconds": round(time.time() - started, 1),
    }

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if status in ("success", "empty") else 1


if __name__ == "__main__":
    raise SystemExit(main())
