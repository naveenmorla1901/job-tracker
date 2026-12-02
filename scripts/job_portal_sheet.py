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
import ast
import csv
import html as html_module
import io
import json
import re
import sys
import time
from collections import Counter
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

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCRAPERS_DIR = REPO_ROOT / "app" / "scrapers"
DEFAULT_SCHEDULER = REPO_ROOT / "app" / "scheduler" / "jobs.py"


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


def _query_value(url: str, key: str) -> str | None:
    from urllib.parse import parse_qs
    values = parse_qs(urlparse(url).query).get(key)
    return values[0] if values else None


def _path_slug(parts: list[str], marker: str, offset: int = 1) -> str | None:
    lower = [part.lower() for part in parts]
    if marker not in lower:
        return None
    index = lower.index(marker) + offset
    return parts[index].lower() if index < len(parts) else None


def _ats(url: str) -> tuple[str, str | None]:
    """Return (ats_name, board_slug) from an official careers URL.

    The slug must identify the employer's board, not a generic path segment.
    Getting this wrong creates false duplicate boards and modules named
    ``careers`` or ``hcmui``.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    parts = [part for part in parsed.path.split("/") if part]

    workday = _workday_parts(url)
    if workday:
        return "workday", workday["tenant"].lower()

    if "greenhouse.io" in host:
        slug = _query_value(url, "for") if "embed" in [p.lower() for p in parts] else (
            parts[0] if parts else None
        )
        return "greenhouse", slug.lower() if slug else None

    if "lever.co" in host:
        return "lever", parts[0].lower() if parts else None

    if "ashbyhq.com" in host:
        return "ashby", parts[0].lower() if parts else None

    if "smartrecruiters.com" in host:
        return "smartrecruiters", parts[0].lower() if parts else None

    if "rippling.com" in host:
        return "rippling", parts[0].lower() if parts else None

    if "gem.com" in host:
        return "gem", parts[0].lower() if parts else None

    if host.endswith(".bamboohr.com"):
        return "bamboohr", host.split(".")[0]

    if host.endswith(".breezy.hr"):
        return "breezy", host.split(".")[0]

    if host.endswith(".teamtailor.com"):
        return "teamtailor", host.split(".")[0]

    if host.endswith(".applytojob.com"):
        return "jazzhr", host.split(".")[0]

    if host.endswith(".icims.com"):
        return "icims", host.split(".")[0]

    if host.endswith(".ultipro.com"):
        # recruiting.ultipro.com/<COMPANY_CODE>/JobBoard/...
        return "ultipro", parts[0].lower() if parts else None

    if "jobvite.com" in host:
        return "jobvite", parts[0].lower() if parts else None

    if "workable.com" in host:
        if host.startswith("apply."):
            return "workable", parts[0].lower() if parts else None
        return "workable", host.split(".")[0]

    if "dayforcehcm.com" in host:
        # jobs.dayforcehcm.com/en-US/<company>/CANDIDATEPORTAL
        lower = [part.lower() for part in parts]
        if "candidateportal" in lower:
            index = lower.index("candidateportal")
            candidates = parts[index - 1::-1] if index else parts[index + 1:]
            for candidate in candidates:
                lowered = candidate.lower()
                if lowered in ("candidateportal", "en-us", "en-ca", "fr-ca"):
                    continue
                return "dayforce", lowered
        return "dayforce", parts[-1].lower() if parts else None

    if "oraclecloud.com" in host:
        return "oracle_hcm", _path_slug(parts, "sites")

    if "taleo.net" in host:
        return "taleo", _path_slug(parts, "careersection")

    if "eightfold.ai" in host:
        return "eightfold", host.split(".")[0]

    if "workforcenow.adp.com" in host:
        return "adp", (_query_value(url, "cid") or "").lower() or None

    if "paylocity.com" in host:
        return "paylocity", parts[-1].lower() if parts else None

    if "jobdiva.com" in host:
        # The board is identified by query tokens, not a readable slug.
        return "jobdiva", None

    if "successfactors.com" in host:
        return "successfactors", None

    if "jobs2web.com" in host:
        return "talentbrew", None

    if "brassring.com" in host:
        return "brassring", None

    if "csod.com" in host:
        return "cornerstone", None

    if "avature.net" in host:
        return "avature", None

    if "phenompeople.com" in host:
        return "phenom", None

    return "unknown", None


ATS_LINK_RE = re.compile(
    r"https?://[^\"'\s<>]+(?:myworkdayjobs|myworkdaysite|greenhouse\.io|lever\.co|"
    r"ashbyhq\.com|smartrecruiters\.com|rippling\.com|gem\.com|eightfold\.ai|"
    r"icims\.com|taleo\.net|oraclecloud\.com|breezy\.hr|bamboohr\.com|"
    r"successfactors\.com|jobs2web\.com|avature\.net|jobvite\.com)[^\"'\s<>]*",
    re.I,
)


def probe_url(url: str) -> dict:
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


# Backward-compatible alias; the daily sheet audit still calls the private name.
_probe = probe_url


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


def load_company_names(path: str | Path = DEFAULT_SCHEDULER) -> dict[str, str]:
    """Read COMPANY_NAMES from the scheduler without importing APScheduler."""
    target = Path(path)
    if not target.exists():
        return {}
    tree = ast.parse(target.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(item, ast.Name) and item.id == "COMPANY_NAMES" for item in node.targets):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                return {}
    return {}


def _module_names(directory: str | Path = DEFAULT_SCRAPERS_DIR) -> set[str]:
    """Return modules that actually export ``get_<name>_jobs``.

    Utility modules such as ``base`` or ``workday_utils`` live in the same
    folder and must not be mistaken for company scrapers.
    """
    target = Path(directory)
    if not target.exists():
        return set()
    names = set()
    for path in target.glob("*.py"):
        if path.name == "__init__.py" or path.name.startswith("_"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(rf"^def get_{re.escape(path.stem)}_jobs\s*\(", text, re.M):
            names.add(path.stem)
    return names


def _normalize_company(value: str) -> str:
    value = (value or "").lower().replace("&", " and ")
    value = re.sub(r"['’]", "", value)
    return re.sub(r"[^a-z0-9]+", "", value)


def _board_key(portal: dict) -> str | None:
    """A stable identity for a job board, used to find duplicate sheet rows."""
    ats = portal.get("ats")
    if not ats or ats == "unknown":
        return None

    if ats == "workday":
        workday = portal.get("workday") or {}
        tenant = (workday.get("tenant") or "").lower()
        host = (workday.get("host") or "").lower()
        site = (workday.get("site") or "").lower()
        if tenant and host and site:
            return f"workday|{tenant}|{host}|{site}"
        return None

    url = portal.get("careers_url")
    parsed = urlparse(url) if url else None
    host = (parsed.hostname or "").lower() if parsed else ""
    path = parsed.path.rstrip("/").lower() if parsed else ""

    if ats == "jobdiva":
        token = _query_value(url, "a") if url else None
        return f"jobdiva|{token or host}" if (token or host) else None

    # These ATSs use a generic site label (careers, hcmui, CX_1, ...). The host
    # is what identifies the employer's board.
    if ats in {
        "oracle_hcm", "successfactors", "talentbrew", "brassring",
        "cornerstone", "avature", "phenom",
    }:
        return f"{ats}|{host}|{path}" if host else None

    slug = (portal.get("suggested_slug") or "").strip().lower()
    if slug:
        return f"{ats}|{slug}"
    if host:
        return f"{ats}|{host}|{path}"
    return None


def annotate_coverage(
    portals: list[dict],
    company_names: dict[str, str] | None = None,
    module_names: set[str] | None = None,
) -> list[dict]:
    """Annotate every portal with its scraper coverage and next action.

    The annotation is intentionally conservative: a portal is ``covered`` only
    when one module is both discoverable (a file in ``app/scrapers``) and
    registered in ``COMPANY_NAMES``. A company-name match can rescue a portal
    whose URL does not expose its ATS, which is how front ends such as Phenom
    or a custom careers page still map to an existing scraper.
    """
    company_names = company_names if company_names is not None else load_company_names()
    module_names = module_names if module_names is not None else _module_names()

    by_display: dict[str, list[str]] = {}
    for slug, display in company_names.items():
        by_display.setdefault(_normalize_company(display), []).append(slug)

    for portal in portals:
        slug = (portal.get("suggested_slug") or _slugify(portal.get("company", ""))).strip()
        matches = by_display.get(_normalize_company(portal.get("company", "")), [])
        match_source = "slug"
        if slug not in company_names and slug not in module_names and len(matches) == 1:
            slug = matches[0]
            match_source = "display"

        module_exists = slug in module_names
        registered = slug in company_names
        portal["effective_slug"] = slug
        portal["match_source"] = match_source
        portal["module_exists"] = module_exists
        portal["registered"] = registered

        probe = portal.get("probe") or {}
        probe_error = (probe.get("error") or "").lower()
        probe_limited = probe_error in ("probe limit reached", "before probe offset")

        if not portal.get("careers_url", "").startswith("http"):
            coverage, action = "no-url", "no-url"
        elif module_exists and registered:
            coverage, action = "covered", "verify"
        elif module_exists:
            coverage, action = "module-only", "register"
        elif registered:
            coverage, action = "registered-only", "build"
        elif portal.get("ats") == "unknown":
            if probe and probe.get("ok") is False and not probe_limited:
                coverage, action = "blocked", "blocked"
            elif probe and probe.get("ok"):
                coverage, action = "manual", "manual"
            else:
                coverage, action = "needs-probe", "probe"
        else:
            coverage, action = "missing", "build"

        portal["coverage"] = coverage
        portal["action"] = action
        if coverage == "covered":
            portal["priority"] = "done"
        elif (portal.get("scrape") or "").strip().upper() == "TRUE":
            portal["priority"] = "P0"
        elif portal.get("ats") != "unknown":
            portal["priority"] = "P1"
        else:
            portal["priority"] = "P2"

    # A board shared by two rows should produce one scraper and one canonical
    # company name, not a duplicate module.
    seen: dict[str, dict] = {}
    for portal in portals:
        key = _board_key(portal)
        if not key:
            continue
        canonical = seen.get(key)
        if canonical is None:
            seen[key] = portal
            continue
        portal["duplicate_of"] = canonical.get("row_number")
        portal["canonical_company"] = canonical.get("company")
        portal["canonical_slug"] = canonical.get("effective_slug")
        portal["coverage"] = "duplicate-board"
        portal["action"] = "map-duplicate"
        portal["priority"] = "done"
    return portals


def coverage_summary(portals: list[dict]) -> dict:
    actions = Counter(portal.get("action", "unknown") for portal in portals)
    priorities = Counter(portal.get("priority", "unknown") for portal in portals)
    total = len(portals)
    covered = sum(1 for portal in portals if portal.get("coverage") == "covered")
    usable = sum(1 for portal in portals if (portal.get("careers_url") or "").startswith("http"))
    return {
        "total": total,
        "usable_urls": usable,
        "covered": covered,
        "coverage_rate": round(covered / total * 100, 1) if total else 0.0,
        "actions": dict(actions),
        "priorities": dict(priorities),
    }


def _apply_probe(portal: dict, probe: dict) -> None:
    portal["probe"] = probe
    if probe.get("workday"):
        portal["ats"] = "workday"
        portal["workday"] = probe["workday"]
        portal["suggested_slug"] = probe["workday"]["tenant"].lower()
    elif probe.get("ats"):
        portal["ats"] = probe["ats"]
        if probe.get("slug"):
            portal["suggested_slug"] = probe["slug"]


def _load_probe_cache(path: str | None) -> dict:
    if not path:
        return {}
    target = Path(path)
    if not target.exists():
        return {}
    try:
        content = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return content if isinstance(content, dict) else {}


def _save_probe_cache(path: str | None, cache: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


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
    parser.add_argument("--probe-limit", type=int, default=50, help="New probes per run; 0 means all")
    parser.add_argument("--probe-offset", type=int, default=0, help="Skip this many selected rows before probing")
    parser.add_argument("--probe-cache", help="JSON file of previous probe results, keyed by careers URL")
    parser.add_argument("--coverage", action="store_true", help="Annotate every row with scraper coverage and action")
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

    probe_cache = _load_probe_cache(args.probe_cache)
    if args.probe:
        limit = len(selected) if args.probe_limit <= 0 else args.probe_limit
        new_probes = 0
        for index, portal in enumerate(selected):
            if index < args.probe_offset:
                portal["probe"] = {"ok": False, "error": "before probe offset"}
                continue
            cached = probe_cache.get(portal["careers_url"])
            if cached:
                _apply_probe(portal, cached)
                continue
            if new_probes >= limit:
                portal["probe"] = {"ok": False, "error": "probe limit reached"}
                continue
            probe = _probe(portal["careers_url"])
            probe_cache[portal["careers_url"]] = probe
            new_probes += 1
            _apply_probe(portal, probe)
        _save_probe_cache(args.probe_cache, probe_cache)

    if args.coverage:
        annotate_coverage(selected)

    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "sheet_id": SHEET_ID,
        "gid": GID,
        "scrape_filter": args.scrape,
        "total_rows": len(portals),
        "selected_rows": len(selected),
        "portals": selected,
    }
    if args.coverage:
        payload["coverage"] = coverage_summary(selected)

    if args.json_out:
        _write_json(args.json_out, payload)

    if args.csv_out:
        fields = [
            "row_number", "company", "careers_url", "date_updated", "filter",
            "scrape", "ats", "suggested_slug", "effective_slug", "module_exists",
            "registered", "coverage", "action", "priority", "duplicate_of",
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
        if args.coverage:
            summary = payload["coverage"]
            print(
                f"Coverage: {summary['covered']}/{summary['total']} rows "
                f"({summary['coverage_rate']}%), {summary['usable_urls']} usable URLs"
            )
            print("Actions: " + ", ".join(
                f"{key}={value}" for key, value in sorted(summary["actions"].items())
            ))
        print(f"{'row':>5}  {'company':<38} {'ats':<12} {'coverage':<14} {'action':<12} {'prio':<5} scrape")
        for portal in selected:
            print(
                f"{portal['row_number']:>5}  {portal['company'][:38]:<38} "
                f"{portal.get('ats', '-'):<12} {portal.get('coverage', '-'):<14} "
                f"{portal.get('action', '-'):<12} {portal.get('priority', '-'):<5} {portal['scrape']}"
            )
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
