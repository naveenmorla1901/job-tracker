"""Read the Job Portal tab of the job-tracker Google Sheet.

The tab is public, so the CSV export endpoint is enough; no Google credentials
are needed to read it. Writes are intentionally not performed here. The script
can emit a small CSV diff for `date_updated` so a human or a Sheets connector
can apply it without touching any other tab.

Examples:
    python scripts/job_portal_sheet.py --scrape true
    python scripts/job_portal_sheet.py --scrape true --json-out daily_reports/portals.json
    python scripts/job_portal_sheet.py --scrape all --csv-out daily_reports/portals.csv
    python scripts/job_portal_sheet.py --verified "ResMed,Toyota" --updates-out daily_reports/updates.csv
"""
from __future__ import annotations

import argparse
import csv
import html as html_module
import io
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

SHEET_ID = "1dUaCQlA1YX1aym7dU5_wViy30hC20GV9mQSyPdgYKWg"
GID = "609406052"
CSV_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&gid={GID}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

WORKDAY_PODS = ("wd1", "wd3", "wd5", "wd12", "wd103", "wd108", "wd503")
_WORKDAY_SITE_CACHE: dict[tuple[str, str], dict] = {}

COLUMNS = [
    "company",
    "careers_url",
    "linkedin_url",
    "date_updated",
    "filter",
    "scrape",
]


def _cell(row: list[str], index: int) -> str:
    return row[index].strip() if index < len(row) and row[index] is not None else ""


def _slugify(value: str) -> str:
    value = (value or "").lower().replace("&", " and ")
    value = re.sub(r"['’]", "", value)
    value = re.sub(r"[^a-z0-9]+", "", value)
    return value


def _workday_parts(url: str) -> dict | None:
    """Return tenant/host/site for a Workday URL, or None.

    Bare tenant hosts (``https://acme.wd5.myworkdayjobs.com``) are valid
    Workday portals but do not carry a site name; ``site`` is then ``None`` and
    the caller can resolve it with :func:`_discover_workday_site`.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if "myworkdayjobs.com" not in host and "myworkdaysite.com" not in host:
        return None

    parts = [part for part in parsed.path.split("/") if part]
    tenant = host.split(".")[0]
    host_label = host.split(".")[1] if host.count(".") >= 3 else ""
    site = ""

    if "cxs" in parts:
        index = parts.index("cxs")
        if len(parts) >= index + 3:
            tenant, site = parts[index + 1], parts[index + 2]
    else:
        # Strip a leading locale such as en-US.
        if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
            parts = parts[1:]
        if parts:
            site = parts[0]

    if not host_label:
        return None

    result = {
        "tenant": tenant,
        "host": host_label,
        "site": site or None,
        "api_url": None,
        "base_url": None,
    }
    if site:
        result["api_url"] = (
            f"https://{tenant}.{host_label}.myworkdayjobs.com/"
            f"wday/cxs/{tenant}/{site}/jobs"
        )
        result["base_url"] = f"https://{tenant}.{host_label}.myworkdayjobs.com/en-US/{site}"
    return result


def _workday_site_from_robots(tenant: str, host: str) -> str | None:
    """Read a tenant's robots.txt and return the first advertised site slug."""
    url = f"https://{tenant}.{host}.myworkdayjobs.com/robots.txt"
    try:
        response = requests.get(url, headers=HEADERS, timeout=15)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None
    match = re.search(r"https://[^/\s]+/([^/\s]+)/siteMap\.xml", response.text)
    return match.group(1) if match else None


def _workday_site_works(tenant: str, host: str, site: str) -> bool:
    """Return True when a tenant/host/site answers the CXS jobs API."""
    api = f"https://{tenant}.{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    headers = {**HEADERS, "Accept": "application/json", "Content-Type": "application/json"}
    headers["Referer"] = f"https://{tenant}.{host}.myworkdayjobs.com/{site}"
    payload = {"appliedFacets": {}, "searchText": "", "limit": 1, "offset": 0}
    try:
        response = requests.post(api, json=payload, headers=headers, timeout=20)
    except requests.RequestException:
        return False
    return response.status_code == 200 and "jobPostings" in response.text


def _discover_workday_site(tenant: str, host: str, company: str = "") -> dict:
    """Resolve the site slug for a bare Workday tenant host.

    Tries the URL's own pod first, then the other public pods, reading each
    tenant's robots.txt. Falls back to common site names checked against the
    CXS API. Returns a dict with ``site``/``host`` when found.
    """
    hosts = [host] + [pod for pod in WORKDAY_PODS if pod != host]
    cached = _WORKDAY_SITE_CACHE.get((tenant, host))
    if cached:
        return dict(cached)
    for candidate_host in hosts:
        site = _workday_site_from_robots(tenant, candidate_host)
        if site and _workday_site_works(tenant, candidate_host, site):
            result = {"site": site, "host": candidate_host, "source": "robots.txt"}
            _WORKDAY_SITE_CACHE[(tenant, host)] = result
            return result

    slug = _slugify(company)
    candidates = [
        "External", "Careers", "careers", "External_Careers", "ExternalCareers",
        f"{tenant}_Careers", f"{tenant.capitalize()}_Careers",
        f"{slug.capitalize()}_Careers", slug.capitalize(), slug,
    ]
    for candidate_host in hosts:
        for site in candidates:
            if not site:
                continue
            if _workday_site_works(tenant, candidate_host, site):
                result = {"site": site, "host": candidate_host, "source": "api"}
                _WORKDAY_SITE_CACHE[(tenant, host)] = result
                return result
            time.sleep(0.5)
    return {}


def _ats(url: str) -> tuple[str, str | None]:
    """Return (ats_name, suggested_slug) from an official careers URL."""
    host = (urlparse(url).hostname or "").lower()
    path = [part for part in urlparse(url).path.split("/") if part]

    workday = _workday_parts(url)
    if workday:
        return "workday", workday["tenant"].lower()

    patterns = [
        ("greenhouse", "greenhouse.io", 0),
        ("lever", "lever.co", 0),
        ("ashby", "ashbyhq.com", 0),
        ("smartrecruiters", "smartrecruiters.com", 0),
        ("rippling", "rippling.com", 0),
        ("gem", "gem.com", 0),
        ("successfactors", "successfactors.com", 0),
        ("talentbrew", "jobs2web.com", 0),
        ("oracle_hcm", "oraclecloud.com", 0),
        ("taleo", "taleo.net", 0),
        ("breezy", "breezy.hr", 0),
        ("bamboohr", "bamboohr.com", 0),
        ("eightfold", "eightfold.ai", 0),
        ("icims", "icims.com", 0),
        ("jobvite", "jobvite.com", 0),
        ("avature", "avature.net", 0),
        ("adp", "workforcenow.adp.com", 0),
        ("dayforce", "dayforcehcm.com", 0),
        ("ultipro", "ultipro.com", 0),
        ("cornerstone", "csod.com", 0),
        ("jobdiva", "jobdiva.com", 0),
        ("jazzhr", "applytojob.com", 0),
        ("teamtailor", "teamtailor.com", 0),
        ("workable", "workable.com", 0),
        ("paylocity", "paylocity.com", 0),
        ("brassring", "brassring.com", 0),
        ("phenom", "phenompeople.com", 0),
    ]
    for name, needle, _ in patterns:
        if needle in host:
            slug = path[0].lower() if path else None
            return name, slug

    # Common ATS URLs whose board slug is the first path segment.
    if "greenhouse.io" in host and len(path) >= 1:
        return "greenhouse", path[0].lower()
    if "lever.co" in host and len(path) >= 1:
        return "lever", path[0].lower()
    if "ashbyhq.com" in host and len(path) >= 1:
        return "ashby", path[0].lower()
    if "smartrecruiters.com" in host and len(path) >= 1:
        return "smartrecruiters", path[0].lower()

    return "unknown", None


ATS_LINK_RE = re.compile(
    r"https?://[^\"'\s<>]+(?:myworkdayjobs|myworkdaysite|greenhouse\.io|lever\.co|"
    r"ashbyhq\.com|smartrecruiters\.com|rippling\.com|gem\.com|eightfold\.ai|"
    r"icims\.com|taleo\.net|oraclecloud\.com|breezy\.hr|bamboohr\.com|"
    r"successfactors\.com|jobs2web\.com|avature\.net|jobvite\.com)[^\"'\s<>]*",
    re.I,
)


def _probe(url: str) -> dict:
    """Fetch an official careers page and look for an embedded ATS link."""
    if not re.match(r"^https?://", url or "", re.I):
        return {"ok": False, "error": "invalid or missing official URL"}

    workday = _workday_parts(url)
    if workday:
        result = {"ok": True, "ats": "workday", "detected_url": url}
        if not workday["site"]:
            company = (urlparse(url).hostname or "").split(".")[0]
            found = _discover_workday_site(workday["tenant"], workday["host"], company)
            if not found:
                return {
                    "ok": False,
                    "ats": "workday",
                    "error": "could not resolve the Workday site slug",
                    "workday": workday,
                }
            workday["site"] = found["site"]
            workday["host"] = found["host"]
            workday["api_url"] = (
                f"https://{workday['tenant']}.{found['host']}.myworkdayjobs.com/"
                f"wday/cxs/{workday['tenant']}/{found['site']}/jobs"
            )
            workday["base_url"] = (
                f"https://{workday['tenant']}.{found['host']}.myworkdayjobs.com/"
                f"en-US/{found['site']}"
            )
            result["site_source"] = found["source"]
        result["workday"] = workday
        try:
            response = requests.get(workday["base_url"], headers=HEADERS, timeout=35)
            result.update(status=response.status_code, final_url=response.url)
        except requests.RequestException as exc:
            result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
        return result

    try:
        response = requests.get(url, headers=HEADERS, timeout=35)
        response.raise_for_status()
    except requests.RequestException as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    links = []
    for match in ATS_LINK_RE.finditer(response.text):
        link = html_module.unescape(match.group(0)).rstrip(").,;\"'")
        if link not in links:
            links.append(link)

    result = {
        "ok": True,
        "status": response.status_code,
        "final_url": response.url,
        "ats_links": links[:5],
    }
    for link in links:
        workday = _workday_parts(link)
        if workday:
            if not workday["site"]:
                tenant = workday["tenant"]
                found = _discover_workday_site(tenant, workday["host"], tenant)
                if found:
                    workday["site"] = found["site"]
                    workday["host"] = found["host"]
                    workday["api_url"] = (
                        f"https://{tenant}.{found['host']}.myworkdayjobs.com/"
                        f"wday/cxs/{tenant}/{found['site']}/jobs"
                    )
                    workday["base_url"] = (
                        f"https://{tenant}.{found['host']}.myworkdayjobs.com/"
                        f"en-US/{found['site']}"
                    )
            result.update({"ats": "workday", "detected_url": link, "workday": workday})
            break
        ats, slug = _ats(link)
        if ats != "unknown":
            result.update({"ats": ats, "detected_url": link, "slug": slug})
            break
    return result


def fetch_csv(url: str = CSV_URL) -> str:
    response = requests.get(url, headers=HEADERS, timeout=60)
    response.raise_for_status()
    return response.content.decode("utf-8-sig", errors="replace")


def parse_rows(text: str) -> list[dict]:
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []

    # The header is informational; the column order is stable.
    portals = []
    for row_number, row in enumerate(rows[1:], start=2):
        company = _cell(row, 0)
        careers_url = _cell(row, 1)
        if not company and not careers_url:
            continue

        ats, slug = _ats(careers_url)
        if not slug:
            slug = _slugify(company)

        portal = {
            "row_number": row_number,
            "company": company,
            "careers_url": careers_url,
            "linkedin_url": _cell(row, 2),
            "date_updated": _cell(row, 3),
            "filter": _cell(row, 4),
            "scrape": _cell(row, 5),
            "ats": ats,
            "suggested_slug": slug,
        }
        workday = _workday_parts(careers_url)
        if workday:
            portal["workday"] = workday
        portals.append(portal)
    return portals


def _matches_scrape(portal: dict, mode: str) -> bool:
    value = (portal.get("scrape") or "").strip().upper()
    if mode == "all":
        return True
    if mode == "true":
        return value == "TRUE"
    return value != "TRUE"


def _write_json(path: str, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _write_csv(path: str, rows: list[dict], fieldnames: list[str]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scrape", choices=("true", "false", "all"), default="true")
    parser.add_argument("--json-out")
    parser.add_argument("--csv-out")
    parser.add_argument("--snapshot", help="Save the raw CSV export here")
    parser.add_argument("--verified", help="Comma-separated company names to mark verified")
    parser.add_argument("--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    parser.add_argument("--updates-out", help="CSV diff of row_number/company/date_updated")
    parser.add_argument("--probe", action="store_true", help="Fetch selected careers pages to detect their ATS")
    parser.add_argument("--probe-limit", type=int, default=50)
    parser.add_argument("--summary", action="store_true", help="Print a compact table instead of JSON")
    parser.add_argument("--url", default=CSV_URL)
    args = parser.parse_args(argv)

    try:
        text = fetch_csv(args.url)
    except Exception as exc:
        print(f"Could not fetch the Job Portal tab: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.snapshot:
        target = Path(args.snapshot)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    portals = parse_rows(text)
    selected = [portal for portal in portals if _matches_scrape(portal, args.scrape)]

    if args.probe:
        for portal in selected[: args.probe_limit]:
            probe = _probe(portal["careers_url"])
            portal["probe"] = probe
            if probe.get("workday"):
                portal["ats"] = "workday"
                portal["workday"] = probe["workday"]
                portal["suggested_slug"] = probe["workday"]["tenant"].lower()
            elif probe.get("ats"):
                portal["ats"] = probe["ats"]
                if probe.get("slug"):
                    portal["suggested_slug"] = probe["slug"]
        for portal in selected[args.probe_limit:]:
            portal["probe"] = {"ok": False, "error": "probe limit reached"}

    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "sheet_id": SHEET_ID,
        "gid": GID,
        "scrape_filter": args.scrape,
        "total_rows": len(portals),
        "selected_rows": len(selected),
        "portals": selected,
    }

    if args.json_out:
        _write_json(args.json_out, payload)

    if args.csv_out:
        fields = [
            "row_number", "company", "careers_url", "date_updated", "filter",
            "scrape", "ats", "suggested_slug",
        ]
        _write_csv(args.csv_out, selected, fields)

    if args.verified:
        wanted = {
            re.sub(r"\s+", " ", name).strip().lower()
            for name in args.verified.split(",")
            if name.strip()
        }
        updates = []
        for portal in portals:
            name = re.sub(r"\s+", " ", portal["company"]).strip().lower()
            if name in wanted:
                updates.append({
                    "row_number": portal["row_number"],
                    "company": portal["company"],
                    "date_updated": args.date,
                })
        if args.updates_out:
            _write_csv(args.updates_out, updates, ["row_number", "company", "date_updated"])
        payload["sheet_updates"] = updates

    if args.summary:
        print(f"Job Portal rows: {len(portals)} total, {len(selected)} selected (scrape={args.scrape})")
        print(f"{'row':>5}  {'company':<42} {'ats':<13} {'host':<6} {'site':<26} scrape")
        for portal in selected:
            workday = portal.get("workday") or {}
            print(
                f"{portal['row_number']:>5}  {portal['company'][:42]:<42} "
                f"{portal['ats']:<13} {workday.get('host') or '-':<6} "
                f"{workday.get('site') or '-':<26} {portal['scrape']}"
            )
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
