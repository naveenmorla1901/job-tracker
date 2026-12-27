"""
Shared fetchers for public job boards (Ashby, Greenhouse, Gem, Rippling,
SuccessFactors, TalentBrew, Workable, iCIMS, UKG/UltiPro, Jobvite, Phenom,
TeamTailor, JazzHR, Comeet, Cornerstone).
Each fetcher returns the project's common job schema grouped by role.

Not a scraper itself: there is no get_ats_boards_jobs, so the scheduler skips it.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dateutil.parser import isoparse, parse as parsedate

from app.role_categories import classify_title

HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}

HTML_HEADERS = {
    **HEADERS,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Skill words the scheduler appends to role searches ("Data Scientist python SQL");
# they are not part of a job title. Only trailing ones are suffixes: "SQL
# Developer" keeps its SQL because the scheduler never appends there.
_NON_TITLE_WORDS = {"python", "sql", "visualization"}

# A title that belongs to one of the role's categories still has to be a
# hands-on technical role. Product/program/sales titles mention AI and data all
# the time without being data or AI jobs.
_PRODUCT_TITLE_RE = re.compile(
    r"product\s+(manager|management|owner|lead)|program\s+manager|project\s+manager|"
    r"account\s+(executive|manager)",
    re.I,
)
_BUSINESS_TITLE_RE = re.compile(
    r"product\s+(manager|management|owner|lead)|program\s+manager|project\s+manager|"
    r"account\s+(executive|manager)|sales|marketing|communications|recruit|talent|"
    r"customer\s+success|business\s+development|partnership",
    re.I,
)
_TECHNICAL_TITLE_RE = re.compile(
    r"\b(engineer|engineering|developer|scientist|analyst|analytics|architect|"
    r"researcher|research|statistician|programmer|administrator|specialist|"
    r"consultant|manager|lead|director|head|technical\s+staff)\b",
    re.I,
)


def _search_phrase(role):
    """Drop trailing scheduler skill suffixes ("python SQL") from a role."""
    words = role.split()
    while len(words) > 1 and words[-1].lower() in _NON_TITLE_WORDS:
        words.pop()
    return " ".join(words)


def _role_matcher(role):
    """Return a predicate for titles that fit a scheduler role.

    The exact word match keeps the old behaviour ("Data Engineer" needs both
    words). The category fallback adds synonyms the boards use instead:
    "Analytics Engineer" for Data Engineering and "Decision Scientist" for
    Data Science. Business titles such as "AI Product Manager" are rejected
    even though their titles contain an AI/data keyword.
    """
    phrase = _search_phrase(role)
    words = re.findall(r"[a-z0-9/]+", phrase.lower())
    patterns = []
    for word in words:
        # "science" should also match "scientist"; "engineer" also "engineering"
        if word == "science":
            patterns.append(re.compile(r"\bscien"))
        elif word == "engineer":
            patterns.append(re.compile(r"\bengineer"))
        else:
            patterns.append(re.compile(rf"\b{re.escape(word)}\b"))
    categories = set(classify_title(phrase))

    def matches(title):
        if not title:
            return False
        if _PRODUCT_TITLE_RE.search(title):
            return False
        lowered = title.lower()
        if patterns and all(pattern.search(lowered) for pattern in patterns):
            return True
        if not categories:
            return False
        if _BUSINESS_TITLE_RE.search(title) or not _TECHNICAL_TITLE_RE.search(title):
            return False
        return bool(categories.intersection(classify_title(title)))

    return matches


def _parse_iso(value):
    # isoparse, not datetime.fromisoformat: on Python 3.8 (the server) the latter
    # rejects "Z" and fractional seconds that aren't 3 or 6 digits
    try:
        parsed = isoparse(value)
    except (TypeError, ValueError):
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _clean(html_or_text, words=250):
    text = BeautifulSoup(html_or_text or "", "html.parser").get_text(separator=" ")
    tokens = text.split()
    return " ".join(tokens[:words]) + ("..." if len(tokens) > words else "") if tokens else "N/A"


def _by_role(jobs, roles, days):
    """Group normalised jobs by matching role, keeping those posted within `days`.

    Compare calendar dates, not timestamps: boards publish date-only values, and
    a job posted exactly `days` ago is inside the window even when its midnight
    timestamp is older than "now minus days".
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    recent = [j for j in jobs if j["_posted"] and j["_posted"].date() >= cutoff]
    results = {}
    for role in roles:
        matches = _role_matcher(role)
        results[role] = [
            {k: v for k, v in j.items() if k != "_posted"}
            for j in recent if matches(j["job_title"])
        ]
    return results


def fetch_ashby_jobs(board, roles, days=7):
    """Jobs from https://jobs.ashbyhq.com/<board> grouped by role."""
    response = requests.get(
        f"https://api.ashbyhq.com/posting-api/job-board/{board}", headers=HEADERS, timeout=30
    )
    response.raise_for_status()
    jobs = []
    for job in response.json().get("jobs", []):
        if not job.get("isListed", True):
            continue
        posted = _parse_iso(job.get("publishedAt"))
        jobs.append({
            "job_title": job.get("title", "N/A"),
            "job_id": job.get("id"),
            "location": job.get("location", "N/A"),
            "job_url": job.get("jobUrl"),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": job.get("employmentType", "N/A"),
            "description": _clean(job.get("descriptionPlain")),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


def _greenhouse_detail(board, job_id):
    response = requests.get(
        f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def _greenhouse_programs(job):
    """Values of a Greenhouse job's multi-select "Program" metadata.

    One board can list several hiring programs (SpaceX's board carries
    Starlink, Starship, SpaceXSI, ...), so callers that only want one program
    filter on this instead of splitting companies by board.
    """
    values = []
    for item in job.get("metadata") or []:
        if item.get("name") == "Program":
            value = item.get("value")
            values.extend(value if isinstance(value, list) else [value])
    return values


def fetch_greenhouse_jobs(board, roles, days=7, program=None, exclude_program=None):
    """Jobs from https://job-boards.greenhouse.io/<board> grouped by role.

    The list endpoint is fetched without ``content=true``: large boards such as
    SpaceX return tens of megabytes of descriptions that are never read for
    titles outside the profile. Descriptions are fetched per job only for
    recent postings whose titles match a searched role.

    ``program`` keeps only postings whose "Program" metadata contains that
    value, and ``exclude_program`` drops postings carrying it, for boards that
    host more than one employer program.
    """
    response = requests.get(
        f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
        headers=HEADERS, timeout=30,
    )
    response.raise_for_status()
    jobs = []
    for job in response.json().get("jobs", []):
        programs = _greenhouse_programs(job)
        if program and program not in programs:
            continue
        if exclude_program and exclude_program in programs:
            continue
        posted = _parse_iso(job.get("first_published") or job.get("updated_at"))
        jobs.append({
            "job_title": job.get("title", "N/A"),
            "job_id": str(job.get("id")),
            "location": (job.get("location") or {}).get("name", "N/A"),
            "job_url": job.get("absolute_url"),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": "N/A",
            "_posted": posted,
        })

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    matchers = [_role_matcher(role) for role in roles]
    detail_jobs = [
        job for job in jobs
        if job["_posted"] and job["_posted"].date() >= cutoff
        and any(matcher(job["job_title"]) for matcher in matchers)
    ]
    failures = []
    if detail_jobs:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(_greenhouse_detail, board, job["job_id"]): job
                for job in detail_jobs[:200]
            }
            for future in as_completed(futures):
                job = futures[future]
                try:
                    detail = future.result()
                except Exception as exc:
                    failures.append(exc)
                    continue
                job["description"] = _clean(detail.get("content"))
    if failures:
        print(f"Error fetching {len(failures)} Greenhouse detail(s) for {board}: {failures[0]}")
    return _by_role(jobs, roles, days)


def fetch_lever_jobs(board, roles, days=7, api_host="api.lever.co"):
    """Jobs from https://jobs.lever.co/<board> grouped by role.

    EU-hosted boards (jobs.eu.lever.co) need api_host="api.eu.lever.co".
    """
    response = requests.get(
        f"https://{api_host}/v0/postings/{board}?mode=json",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    jobs = []
    for job in response.json():
        created = job.get("createdAt")
        posted = None
        if isinstance(created, (int, float)):
            posted = datetime.fromtimestamp(created / 1000, tz=timezone.utc)
        categories = job.get("categories") or {}
        locations = categories.get("allLocations") or []
        jobs.append({
            "job_title": job.get("text", "N/A"),
            "job_id": job.get("id"),
            "location": categories.get("location")
            or (", ".join(locations) if locations else "N/A"),
            "job_url": job.get("hostedUrl") or job.get("applyUrl"),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": categories.get("commitment", "N/A"),
            "description": _clean(
                job.get("descriptionPlain") or job.get("description") or ""
            ),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


def _smartrecruiters_detail(company, posting_id):
    response = requests.get(
        f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{posting_id}",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def fetch_smartrecruiters_jobs(company, roles, days=7):
    """Jobs from a SmartRecruiters company board, grouped by role.

    The list endpoint does not include descriptions, so detail pages are fetched
    only for titles that match one of the searched roles.
    """
    postings = []
    offset = 0
    while True:
        response = requests.get(
            f"https://api.smartrecruiters.com/v1/companies/{company}/postings",
            params={"limit": 100, "offset": offset},
            headers=HEADERS,
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        page = payload.get("content", [])
        postings.extend(page)
        offset += len(page)
        if not page or offset >= payload.get("totalFound", 0):
            break

    matchers = [_role_matcher(role) for role in roles]
    selected = [
        posting
        for posting in postings
        if any(matcher(posting.get("name", "")) for matcher in matchers)
    ]

    details = {}
    if selected:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(
                    _smartrecruiters_detail, company, posting.get("id")
                ): posting.get("id")
                for posting in selected[:120]
                if posting.get("id")
            }
            for future in as_completed(futures):
                posting_id = futures[future]
                try:
                    details[posting_id] = future.result()
                except Exception as exc:
                    print(f"Error fetching SmartRecruiters detail {posting_id}: {exc}")

    jobs = []
    for posting in selected:
        detail = details.get(posting.get("id"), {})
        sections = (detail.get("jobAd") or {}).get("sections") or {}
        description = " ".join(
            section.get("text", "")
            for section in sections.values()
            if isinstance(section, dict)
        )
        posted = _parse_iso(posting.get("releasedDate"))
        location = posting.get("location") or {}
        jobs.append({
            "job_title": posting.get("name", "N/A"),
            "job_id": str(posting.get("id") or ""),
            "location": location.get("fullLocation")
            or ", ".join(
                part for part in (
                    location.get("city"), location.get("region"),
                    location.get("country"),
                ) if part
            )
            or "N/A",
            "job_url": f"https://jobs.smartrecruiters.com/{company}/{posting.get('id')}",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": (posting.get("typeOfEmployment") or {}).get(
                "label", "N/A"
            ),
            "description": _clean(description),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# The public board API. ats.rippling.com/api/v1/board/... now answers 403.
_RIPPLING_API = "https://api.rippling.com/platform/api/ats/v1/board"


def _rippling_detail(board, posting):
    response = requests.get(
        f"{_RIPPLING_API}/{board}/jobs/{posting['uuid']}",
        headers=HEADERS, timeout=30,
    )
    response.raise_for_status()
    return response.json()


def fetch_rippling_jobs(board, roles, days=7):
    """Jobs from https://ats.rippling.com/<board>/jobs grouped by role."""
    response = requests.get(
        f"{_RIPPLING_API}/{board}/jobs",
        headers=HEADERS, timeout=30,
    )
    response.raise_for_status()
    postings = []
    seen = set()
    for posting in response.json():
        uuid = posting.get("uuid")
        if uuid and uuid not in seen:
            seen.add(uuid)
            postings.append(posting)

    details = []
    failures = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(_rippling_detail, board, p) for p in postings]
        for future in futures:
            try:
                details.append(future.result())
            except Exception as exc:
                # A single missing detail page should not hide the rest of the board.
                failures.append(exc)

    if postings and not details:
        reason = failures[0] if failures else "no postings"
        raise RuntimeError(f"Rippling board {board}: no job details could be fetched: {reason}")
    if failures:
        print(f"Error fetching {len(failures)} Rippling job detail(s) for {board}: {failures[0]}")

    jobs = []
    for detail in details:
        posted = _parse_iso(detail.get("createdOn"))
        description = detail.get("description") or {}
        locations = [loc for loc in (detail.get("workLocations") or []) if loc]
        jobs.append({
            "job_title": detail.get("name", "N/A"),
            "job_id": detail.get("uuid"),
            "location": ", ".join(locations) if locations else "N/A",
            "job_url": detail.get("url"),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": (detail.get("employmentType") or {}).get("id") or "N/A",
            "description": _clean(" ".join(
                part for part in (description.get("company"), description.get("role")) if part
            )),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


_GEM_URL = "https://jobs.gem.com/api/public/graphql"
_GEM_HEADERS = {
    **HEADERS,
    "Content-Type": "application/json",
    "Origin": "https://jobs.gem.com",
}
_GEM_LIST_QUERY = """
query JobBoardList($boardId: String!) {
  oatsExternalJobPostings(boardId: $boardId) {
    jobPostings {
      extId
      title
      locations { name }
      job { employmentType }
    }
  }
}
"""
_GEM_DETAIL_QUERY = """
query ExternalJobPosting($boardId: String!, $extId: String!) {
  oatsExternalJobPosting(boardId: $boardId, extId: $extId) {
    extId
    title
    firstPublishedTsSec
    startDateTs
    locations { name }
    job { employmentType requisitionId }
    descriptionHtml
  }
}
"""


def _gem_query(query, variables):
    response = requests.post(
        _GEM_URL,
        json={"query": query, "variables": variables},
        headers=_GEM_HEADERS, timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        raise RuntimeError(payload["errors"][0].get("message", "Gem GraphQL error"))
    return payload.get("data") or {}


def _gem_detail(board, posting):
    data = _gem_query(_GEM_DETAIL_QUERY, {"boardId": board, "extId": posting["extId"]})
    return data.get("oatsExternalJobPosting") or {}


def _gem_posted(detail):
    timestamp = detail.get("firstPublishedTsSec") or detail.get("startDateTs")
    if isinstance(timestamp, (int, float)):
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    return _parse_iso(timestamp)


def fetch_gem_jobs(board, roles, days=7):
    """Jobs from https://jobs.gem.com/<board> grouped by role."""
    data = _gem_query(_GEM_LIST_QUERY, {"boardId": board})
    postings = (data.get("oatsExternalJobPostings") or {}).get("jobPostings") or []
    postings = [p for p in postings if p.get("extId")]

    details = []
    failures = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(_gem_detail, board, p) for p in postings]
        for future in futures:
            try:
                details.append(future.result())
            except Exception as exc:
                failures.append(exc)

    if postings and not details:
        reason = failures[0] if failures else "no postings"
        raise RuntimeError(f"Gem board {board}: no job details could be fetched: {reason}")
    if failures:
        print(f"Error fetching {len(failures)} Gem job detail(s) for {board}: {failures[0]}")

    jobs = []
    for detail in details:
        posted = _gem_posted(detail)
        locations = [loc.get("name") for loc in (detail.get("locations") or []) if loc.get("name")]
        jobs.append({
            "job_title": detail.get("title", "N/A"),
            "job_id": detail.get("extId"),
            "location": ", ".join(locations) if locations else "N/A",
            "job_url": f"https://jobs.gem.com/{board}/{detail.get('extId', '')}",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": (detail.get("job") or {}).get("employmentType") or "N/A",
            "description": _clean(detail.get("descriptionHtml")),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- SuccessFactors Career Site Builder -------------------------------------
# Boston Scientific left Workday for SAP SuccessFactors. Its public search page
# matches a quoted phrase against titles and descriptions; the job page carries
# the posting date in <meta itemprop="datePosted">. The RSS feed only returns
# the 20 newest matches and some sites ignore the phrase, so it is a fallback:
# sites on SAP's newer JavaScript-rendered search page (Colgate, BASF, Amway,
# A.O. Smith, Doosan) serve no results table, only the RSS feed.

_SF_PAGE_SIZE = 25
_SF_MAX_PAGES = 8
_SF_JOB_ID_RE = re.compile(r"/(\d+)/?$")


def _successfactors_date(value):
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _successfactors_list_date(text):
    """Parse dates shown on SF search rows (e.g. ``1 Dec 2026``)."""
    value = (text or "").strip()
    if not value:
        return None
    for fmt in ("%d %b %Y", "%m/%d/%Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return _successfactors_date(value)


def _successfactors_rss(search_url, phrase):
    """Candidate jobs from the site's RSS feed (newest 20 matches)."""
    parts = urlparse(search_url)
    feed_url = f"{parts.scheme}://{parts.netloc}/services/rss/job/"
    response = requests.get(
        feed_url,
        params={"locale": "en_US", "keywords": f'"{phrase}"'},
        headers=HTML_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "xml")
    candidates = []
    for item in soup.find_all("item"):
        link = (item.find("link").get_text(strip=True) if item.find("link") else "")
        link = link.split("?", 1)[0]  # drop the feed's utm_* tracking query
        match = _SF_JOB_ID_RE.search(urlparse(link).path)
        if not match:
            continue  # placeholder item such as "No jobs currently available"
        title = item.find("title").get_text(" ", strip=True) if item.find("title") else "N/A"
        location = "N/A"
        loc_match = re.search(r"\(([^()]*)\)\s*$", title)
        if loc_match:
            location = loc_match.group(1)
            title = title[:loc_match.start()].strip()
        description = item.find("description")
        candidates.append({
            "job_title": title,
            "job_id": match.group(1),
            "location": location,
            "job_url": link,
            "_posted": _successfactors_date(
                item.find("pubDate").get_text(strip=True) if item.find("pubDate") else None
            ),
            "_description": _clean(
                BeautifulSoup(description.get_text(), "html.parser").get_text(" ", strip=True)
            ) if description else "N/A",
        })
    return candidates


def _successfactors_search(search_url, role):
    """Return candidate job cards for one quoted-phrase search."""
    phrase = _search_phrase(role)
    if not phrase:
        return []
    candidates = []
    for page in range(_SF_MAX_PAGES):
        try:
            response = requests.get(
                search_url,
                params={"q": f'"{phrase}"', "startrow": page * _SF_PAGE_SIZE},
                headers=HTML_HEADERS,
                timeout=30,
            )
            response.raise_for_status()
        except Exception as exc:
            print(f"Error fetching {role} jobs: {exc}")
            break
        soup = BeautifulSoup(response.text, "html.parser")
        if page == 0 and soup.select_one("table#searchresults") is None:
            try:
                return _successfactors_rss(search_url, phrase)
            except Exception as exc:
                print(f"Error fetching {role} jobs from RSS: {exc}")
                return []
        rows = soup.select("table#searchresults tbody tr.data-row")
        for row in rows:
            link = row.select_one("a.jobTitle-link")
            if not link:
                continue
            href = link.get("href") or ""
            match = _SF_JOB_ID_RE.search(urlparse(href).path)
            if not match:
                continue
            location_el = row.select_one("td.colLocation span.jobLocation")
            date_el = row.select_one("span.jobDate")
            candidates.append({
                "job_title": link.get_text(" ", strip=True),
                "job_id": match.group(1),
                "location": location_el.get_text(" ", strip=True) if location_el else "N/A",
                "job_url": urljoin(search_url, href),
                "_posted": _successfactors_list_date(
                    date_el.get_text(" ", strip=True) if date_el else ""
                ),
            })
        if len(rows) < _SF_PAGE_SIZE:
            break
    return candidates


def _successfactors_detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    date_meta = soup.find("meta", {"itemprop": "datePosted"})
    description_el = soup.select_one("div.jobDisplay div.content")
    return {
        "posted": _successfactors_date(date_meta.get("content") if date_meta else None),
        "description": _clean(description_el.get_text(" ", strip=True)) if description_el else "N/A",
    }


def fetch_successfactors_jobs(search_url, roles, days=7):
    """Jobs from a SuccessFactors Career Site Builder site, grouped by role."""
    candidates = {}
    for role in roles:
        for job in _successfactors_search(search_url, role):
            candidates.setdefault(job["job_id"], job)

    matchers = [_role_matcher(role) for role in roles]
    matched = [
        job for job in candidates.values()
        if any(matcher(job["job_title"]) for matcher in matchers)
    ]

    jobs = []
    failures = []
    # RSS items already carry the posting text and date; on the newer SF pages
    # the job page holds only company boilerplate, so skip its detail fetch.
    for job in [job for job in matched if "_description" in job]:
        posted = job.get("_posted")
        jobs.append({
            **{k: v for k, v in job.items() if k not in ("_posted", "_description")},
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": job["_description"],
            "_posted": posted,
        })
    matched = [job for job in matched if "_description" not in job]
    if matched:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(_successfactors_detail, job["job_url"]): job
                for job in matched
            }
            for future in as_completed(futures):
                job = futures[future]
                try:
                    detail = future.result()
                except Exception as exc:
                    failures.append(exc)
                    posted = job.get("_posted")
                    jobs.append({
                        **{k: v for k, v in job.items() if k != "_posted"},
                        "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                        "employment_type": "N/A",
                        "description": "N/A",
                        "_posted": posted,
                    })
                    continue
                posted = detail["posted"] or job.get("_posted")
                description = detail["description"]
                jobs.append({
                    **{k: v for k, v in job.items() if k != "_posted"},
                    "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                    "employment_type": "N/A",
                    "description": description,
                    "_posted": posted,
                })
    if failures:
        print(f"Error fetching {len(failures)} job detail(s): {failures[0]}")
    return _by_role(jobs, roles, days)


# --- TalentBrew / Radancy ----------------------------------------------------
# Synopsys' career site runs on TalentBrew. Its search results module exposes
# the same HTML the page renders through an AJAX endpoint, which can return 100
# rows at once instead of the 15 the page shows.

_TB_DATE_RE = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})")
_TB_PAGE_SIZE = 100
_TB_MAX_PAGES = 2


def _talentbrew_detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(data, list):
            data = next((item for item in data if item.get("@type") == "JobPosting"), {})
        if data.get("@type") == "JobPosting":
            return {
                "datePosted": data.get("datePosted"),
                "employmentType": data.get("employmentType"),
                "description": _clean(data.get("description")),
            }
    return {}


def _talentbrew_page(base_url, role, page, search_type="1"):
    keyword = _search_phrase(role) or role
    response = requests.get(
        f"{base_url.rstrip('/')}/search-jobs/results",
        params={
            "ActiveFacetID": "0",
            "CurrentPage": str(page),
            "RecordsPerPage": str(_TB_PAGE_SIZE),
            "DistanceRadius": "0",
            "SearchResultsModuleName": "Search Results",
            "SearchFiltersModuleName": "Search Filters",
            "SortCriteria": "0",
            "SortDirection": "1",
            "SearchType": str(search_type),
            "SearchResultType": "0",
            "ResultsType": "0",
            "Keywords": keyword,
        },
        headers={
            **HEADERS,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{base_url.rstrip('/')}/search-jobs?k={quote(keyword)}",
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    return BeautifulSoup(payload.get("results") or "", "html.parser")


def _talentbrew_parse_items(soup, base_url, seen):
    """Parse classic and compact TalentBrew result markup into job dicts."""
    jobs = []
    items = soup.select("li.search-results-list__list-item")
    if items:
        for item in items:
            link = item.select_one("a.sr-job-link")
            if not link:
                continue
            href = link.get("href") or ""
            job_id = link.get("data-job-id") or ""
            if not href or not job_id or job_id in seen:
                continue
            title_el = link.select_one("h2")
            title = title_el.get_text(" ", strip=True) if title_el else ""
            if not title:
                continue
            seen.add(job_id)
            location_el = item.select_one("span.job-location")
            location = location_el.get_text(" ", strip=True) if location_el else "N/A"
            date_el = item.select_one("span.job-date-posted")
            date_text = date_el.get_text(" ", strip=True) if date_el else ""
            date_match = _TB_DATE_RE.search(date_text)
            posted = None
            if date_match:
                try:
                    posted = datetime.strptime(date_match.group(1), "%m/%d/%Y").replace(
                        tzinfo=timezone.utc
                    )
                except ValueError:
                    posted = None
            jobs.append({
                "job_title": title,
                "job_id": job_id,
                "location": location,
                "job_url": urljoin(base_url, href),
                "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                "employment_type": "N/A",
                "description": "N/A",
                "_posted": posted,
            })
        return jobs, len(items)

    # Compact Radancy markup (e.g. Cargill): bare <li><a href="/.../job/.../ID">Title Loc</a>
    compact = 0
    for link in soup.select("a[href*='/job/']"):
        href = link.get("href") or ""
        match = re.search(r"/(\d+)/?$", urlparse(href).path)
        if not match:
            continue
        job_id = match.group(1)
        if job_id in seen:
            continue
        raw = link.get_text(" ", strip=True)
        if not raw:
            continue
        location_el = link.select_one("div.job-location, span.job-location")
        location = location_el.get_text(" ", strip=True) if location_el else "N/A"
        title = raw
        if location != "N/A" and raw.endswith(location):
            title = raw[: -len(location)].strip(" |-") or raw
        seen.add(job_id)
        compact += 1
        # No list date on compact cards; keep as "now" so role matches still surface.
        posted = datetime.now(timezone.utc)
        jobs.append({
            "job_title": title,
            "job_id": job_id,
            "location": location,
            "job_url": urljoin(base_url, href),
            "date_posted": posted.strftime("%Y-%m-%d"),
            "employment_type": "N/A",
            "description": "N/A",
            "_posted": posted,
        })
    return jobs, compact


def fetch_talentbrew_jobs(base_url, roles, days=7):
    """Jobs from a TalentBrew site's search results, grouped by role."""
    jobs = []
    seen = set()
    for role in roles:
        got_any = False
        for search_type in ("1", "5"):
            page_jobs = 0
            for page in range(1, _TB_MAX_PAGES + 1):
                try:
                    soup = _talentbrew_page(base_url, role, page, search_type=search_type)
                except Exception as exc:
                    print(f"Error fetching {role} jobs: {exc}")
                    break
                parsed, item_count = _talentbrew_parse_items(soup, base_url, seen)
                if not item_count:
                    break
                jobs.extend(parsed)
                page_jobs += item_count
                got_any = True
                if item_count < _TB_PAGE_SIZE:
                    break
            if got_any:
                break

    # Fetch descriptions only for recent jobs that actually match a role.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    matchers = [_role_matcher(role) for role in roles]
    detail_jobs = [
        job for job in jobs
        if job["_posted"] and job["_posted"].date() >= cutoff
        and any(matcher(job["job_title"]) for matcher in matchers)
    ]
    if detail_jobs:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(_talentbrew_detail, job["job_url"]): job
                for job in detail_jobs
            }
            for future in as_completed(futures):
                job = futures[future]
                try:
                    detail = future.result()
                except Exception:
                    detail = {}
                if detail:
                    job["description"] = detail.get("description") or "N/A"
                    job["employment_type"] = detail.get("employmentType") or "N/A"
    return _by_role(jobs, roles, days)


# --- Oracle HCM Cloud --------------------------------------------------------
# Oracle's Candidate Experience sites expose the same search API the page uses.
# A single unfiltered query returns every posting in the date window, which is
# more complete than replaying the scheduler's 22 role searches.

_ORACLE_PAGE_SIZE = 100
_ORACLE_MAX_JOBS = 1500
_ORACLE_FACETS = (
    "LOCATIONS;WORK_LOCATIONS;WORKPLACE_TYPES;TITLES;CATEGORIES;"
    "ORGANIZATIONS;POSTING_DATES;FLEX_FIELDS"
)


def _oracle_hcm_page(host, site, days, offset):
    finder = (
        f"findReqs;siteNumber={site},facetsList={_ORACLE_FACETS},"
        f"limit={_ORACLE_PAGE_SIZE},selectedPostingDatesFacet={days},"
        f"sortBy=POSTING_DATES_DESC,offset={offset}"
    )
    response = requests.get(
        f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
        params={
            "onlyData": "true",
            "expand": "requisitionList.secondaryLocations",
            "finder": finder,
        },
        headers=HEADERS,
        timeout=45,
    )
    response.raise_for_status()
    items = response.json().get("items") or [{}]
    return items[0]


def _oracle_hcm_detail(host, site, requisition_id):
    response = requests.get(
        f"https://{host}/hcmRestApi/resources/latest/"
        "recruitingCEJobRequisitionDetails",
        params={
            "expand": "all",
            "onlyData": "true",
            "finder": f'ById;Id="{requisition_id}",siteNumber={site}',
        },
        headers=HEADERS,
        timeout=45,
    )
    response.raise_for_status()
    items = response.json().get("items") or [{}]
    return items[0]


def fetch_oracle_hcm_jobs(host, site, roles, days=7):
    """Jobs from an Oracle HCM Candidate Experience site, grouped by role."""
    requisitions = {}
    offset = 0
    total = None
    while offset < _ORACLE_MAX_JOBS:
        page = _oracle_hcm_page(host, site, days, offset)
        if total is None:
            total = page.get("TotalJobsCount") or 0
        rows = page.get("requisitionList") or []
        for row in rows:
            requisition_id = row.get("Id")
            if requisition_id:
                requisitions.setdefault(str(requisition_id), row)
        offset += len(rows)
        if not rows or offset >= total or len(rows) < _ORACLE_PAGE_SIZE:
            break

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    matchers = [_role_matcher(role) for role in roles]
    matched = []
    for row in requisitions.values():
        posted = _parse_iso(row.get("PostedDate"))
        if not posted or posted.date() < cutoff:
            continue
        if any(matcher(row.get("Title", "")) for matcher in matchers):
            matched.append(row)

    details = {}
    failures = []
    if matched:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(
                    _oracle_hcm_detail, host, site, row["Id"]
                ): row["Id"]
                for row in matched[:200]
            }
            for future in as_completed(futures):
                requisition_id = futures[future]
                try:
                    details[requisition_id] = future.result()
                except Exception as exc:
                    failures.append(exc)
    if failures:
        print(f"Error fetching {len(failures)} Oracle HCM detail(s) for {host}: {failures[0]}")

    jobs = []
    for row in matched:
        detail = details.get(row["Id"]) or row
        posted = _parse_iso(detail.get("ExternalPostedStartDate")) or _parse_iso(
            row.get("PostedDate")
        )
        locations = []
        for value in [row.get("PrimaryLocation")] + [
            loc.get("Name") for loc in (row.get("secondaryLocations") or [])
        ]:
            if value and value not in locations:
                locations.append(value)
        description = " ".join(
            value for value in (
                detail.get("ExternalDescriptionStr"),
                detail.get("ExternalResponsibilitiesStr"),
                detail.get("ExternalQualificationsStr"),
            ) if value
        )
        jobs.append({
            "job_title": detail.get("Title") or row.get("Title", "N/A"),
            "job_id": str(row["Id"]),
            # Multi-location Oracle postings can list a dozen cities; the
            # jobs.location column is VARCHAR(255).
            "location": (", ".join(locations) if locations else "N/A")[:255],
            "job_url": (
                f"https://{host}/hcmUI/CandidateExperience/en/sites/"
                f"{site}/job/{row['Id']}"
            ),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": detail.get("JobSchedule") or "N/A",
            "description": _clean(description),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- Taleo ------------------------------------------------------------------
# Taleo's newer career sites render one accordion block per requisition. The
# detail page carries a JobPosting JSON-LD block with the posting date and full
# description.

_TALEO_MAX_JOBS = 100


def _taleo_detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except (TypeError, ValueError):
            continue
        if data.get("@type") == "JobPosting":
            return data
    return {}


def fetch_taleo_jobs(search_url, roles, days=7):
    """Jobs from a Taleo v2 search results page, grouped by role."""
    response = requests.get(search_url, headers=HTML_HEADERS, timeout=45)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    candidates = {}
    for block in soup.select("div.oracletaleocwsv2-accordion-block"):
        link = block.select_one("h4.oracletaleocwsv2-head-title a.viewJobLink")
        if not link:
            continue
        href = link.get("href") or ""
        match = re.search(r"[?&]rid=(\d+)", href)
        if not match:
            continue
        info = block.select_one("div.oracletaleocwsv2-accordion-head-info")
        values = [
            div.get_text(" ", strip=True)
            for div in (info.select("div") if info else [])
            if div.get_text(" ", strip=True)
        ]
        # values: country, city, job id
        location = ", ".join(values[1:2] or values[:1]) or "N/A"
        candidates[match.group(1)] = {
            "job_title": link.get_text(" ", strip=True),
            "job_id": match.group(1),
            "location": location,
            "job_url": href,
            "date_posted": None,
            "employment_type": "N/A",
            "description": "N/A",
            "_posted": None,
        }

    failures = []
    for job in list(candidates.values())[:_TALEO_MAX_JOBS]:
        try:
            detail = _taleo_detail(job["job_url"])
        except Exception as exc:
            failures.append(exc)
            continue
        posted = _parse_iso(detail.get("datePosted"))
        if posted:
            job["_posted"] = posted
            job["date_posted"] = posted.strftime("%Y-%m-%d")
        if detail.get("description"):
            job["description"] = _clean(detail["description"])
        if detail.get("employmentType"):
            job["employment_type"] = detail["employmentType"]
    if failures:
        print(f"Error fetching {len(failures)} Taleo detail(s): {failures[0]}")
    return _by_role(list(candidates.values()), roles, days)


# --- Breezy HR ---------------------------------------------------------------
# The board JSON lists every position but no description; detail pages carry a
# JobPosting JSON-LD block.

def _breezy_detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except (TypeError, ValueError):
            continue
        if data.get("@type") == "JobPosting":
            return data
    return {}


def fetch_breezy_jobs(board, roles, days=7):
    """Jobs from https://<board>.breezy.hr grouped by role."""
    response = requests.get(f"https://{board}.breezy.hr/json", headers=HEADERS, timeout=30)
    response.raise_for_status()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    matchers = [_role_matcher(role) for role in roles]
    candidates = []
    for posting in response.json():
        posted = _parse_iso(posting.get("published_date"))
        if not posted or posted.date() < cutoff:
            continue
        location = posting.get("location") or {}
        candidates.append({
            "job_title": posting.get("name", "N/A"),
            "job_id": posting.get("id"),
            "location": location.get("name") or ", ".join(
                part for part in (
                    location.get("city"),
                    (location.get("country") or {}).get("name"),
                ) if part
            ) or "N/A",
            "job_url": posting.get("url"),
            "date_posted": posted.strftime("%Y-%m-%d"),
            "employment_type": (posting.get("type") or {}).get("name", "N/A"),
            "description": "N/A",
            "_posted": posted,
        })

    matched = [
        job for job in candidates
        if any(matcher(job["job_title"]) for matcher in matchers)
    ]
    failures = []
    if matched:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(_breezy_detail, job["job_url"]): job
                for job in matched[:100]
            }
            for future in as_completed(futures):
                job = futures[future]
                try:
                    detail = future.result()
                except Exception as exc:
                    failures.append(exc)
                    continue
                if detail.get("description"):
                    job["description"] = _clean(detail["description"])
                if detail.get("employmentType"):
                    job["employment_type"] = detail["employmentType"]
    if failures:
        print(f"Error fetching {len(failures)} Breezy detail(s) for {board}: {failures[0]}")
    return _by_role(candidates, roles, days)


# --- BambooHR ---------------------------------------------------------------
# BambooHR's public careers JSON lists active openings; the detail page exposes
# the description through its Open Graph tags. The list has no posting date, so
# active openings are treated as current.

def _bamboohr_detail(board, job_id):
    response = requests.get(
        f"https://{board}.bamboohr.com/careers/{job_id}",
        headers=HTML_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    description = soup.find("meta", {"property": "og:description"})
    return {
        "description": description.get("content") if description else None,
    }


def fetch_bamboohr_jobs(board, roles, days=7):
    """Jobs from https://<board>.bamboohr.com/careers grouped by role."""
    response = requests.get(
        f"https://{board}.bamboohr.com/careers/list", headers=HEADERS, timeout=30
    )
    response.raise_for_status()
    matchers = [_role_matcher(role) for role in roles]
    now = datetime.now(timezone.utc)
    candidates = []
    for posting in response.json().get("result", []):
        location = posting.get("location") or {}
        candidates.append({
            "job_title": posting.get("jobOpeningName", "N/A"),
            "job_id": str(posting.get("id")),
            "location": ", ".join(
                part for part in (location.get("city"), location.get("state")) if part
            ) or "N/A",
            "job_url": f"https://{board}.bamboohr.com/careers/{posting.get('id')}",
            # BambooHR's list has no posting date. Leave it empty so upsert_job
            # keeps the stored date (first_seen for a new job) instead of
            # stamping every opening as posted today on every scrape.
            "date_posted": None,
            "employment_type": posting.get("employmentStatusLabel") or "N/A",
            "description": "N/A",
            "_posted": now,
        })

    matched = [
        job for job in candidates
        if any(matcher(job["job_title"]) for matcher in matchers)
    ]
    failures = []
    if matched:
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(_bamboohr_detail, board, job["job_id"]): job
                for job in matched[:100]
            }
            for future in as_completed(futures):
                job = futures[future]
                try:
                    detail = future.result()
                except Exception as exc:
                    failures.append(exc)
                    continue
                if detail.get("description"):
                    job["description"] = _clean(detail["description"])
    if failures:
        print(f"Error fetching {len(failures)} BambooHR detail(s) for {board}: {failures[0]}")
    return _by_role(candidates, roles, days)


# --- Eightfold PCS -----------------------------------------------------------
# Autodesk's current careers site runs on Eightfold. The old Workday "Ext"
# board is nearly empty, while Eightfold's public search API returns the real
# openings with a posted timestamp. Descriptions come from position_details.

_EIGHTFOLD_PAGE_SIZE = 100
_EIGHTFOLD_MAX_PAGES = 5


def _eightfold_date(position):
    timestamp = position.get("postedTs") or position.get("creationTs")
    if isinstance(timestamp, (int, float)):
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    return _parse_iso(timestamp)


def _eightfold_search(base_url, domain, role):
    phrase = _search_phrase(role) or role
    positions = []
    for page in range(_EIGHTFOLD_MAX_PAGES):
        response = requests.get(
            f"{base_url}/api/pcsx/search",
            params={
                "domain": domain,
                "query": phrase,
                "start": page * _EIGHTFOLD_PAGE_SIZE,
                "num": _EIGHTFOLD_PAGE_SIZE,
            },
            headers=HEADERS, timeout=30,
        )
        response.raise_for_status()
        data = response.json().get("data") or {}
        page_positions = data.get("positions") or []
        positions.extend(page_positions)
        total = data.get("count") or 0
        if len(page_positions) < _EIGHTFOLD_PAGE_SIZE or len(positions) >= total:
            break
    return positions


def _eightfold_detail(base_url, domain, position):
    response = requests.get(
        f"{base_url}/api/pcsx/position_details",
        params={"position_id": position["id"], "domain": domain, "hl": "en"},
        headers=HEADERS, timeout=30,
    )
    response.raise_for_status()
    return response.json().get("data") or {}


def fetch_eightfold_jobs(base_url, domain, roles, days=7):
    """Jobs from an Eightfold PCS site (e.g. jobs.autodesk.com) grouped by role."""
    base_url = base_url.rstrip("/")
    candidates = {}
    search_failures = []
    for role in roles:
        try:
            for position in _eightfold_search(base_url, domain, role):
                position_id = position.get("id")
                if position_id is not None:
                    candidates.setdefault(position_id, position)
        except Exception as exc:
            search_failures.append(exc)
            print(f"Error fetching {role} jobs: {exc}")

    if not candidates and search_failures:
        raise RuntimeError(f"Eightfold site {base_url}: {search_failures[0]}")

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    matchers = [_role_matcher(role) for role in roles]
    matched = []
    for position in candidates.values():
        posted = _eightfold_date(position)
        if not posted or posted.date() < cutoff:
            continue
        if any(matcher(position.get("name", "")) for matcher in matchers):
            matched.append(position)

    jobs = []
    failures = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(_eightfold_detail, base_url, domain, position): position
            for position in matched
        }
        for future in as_completed(futures):
            position = futures[future]
            try:
                detail = future.result()
            except Exception as exc:
                failures.append(exc)
                detail = {}
            detail = detail or position
            posted = _eightfold_date(detail) or _eightfold_date(position)
            locations = detail.get("locations") or position.get("locations") or []
            locations = list(dict.fromkeys(locations))
            jobs.append({
                "job_title": detail.get("name") or position.get("name", "N/A"),
                "job_id": detail.get("displayJobId") or position.get("displayJobId"),
                "location": ", ".join(locations) if locations else "N/A",
                "job_url": detail.get("publicUrl") or urljoin(
                    base_url, detail.get("positionUrl") or position.get("positionUrl") or ""
                ),
                "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                "employment_type": "N/A",
                "description": _clean(detail.get("jobDescription")),
                "_posted": posted,
            })
    if failures:
        print(f"Error fetching {len(failures)} Eightfold job detail(s): {failures[0]}")
    return _by_role(jobs, roles, days)


# --- Workable widget ---------------------------------------------------------

def fetch_workable_jobs(account, roles, days=7):
    """Jobs from https://apply.workable.com/<account> via the public widget API."""
    response = requests.get(
        f"https://apply.workable.com/api/v1/widget/accounts/{account}",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    jobs = []
    for posting in response.json().get("jobs", []):
        posted = _parse_iso(posting.get("published_on") or posting.get("created_at"))
        location = ", ".join(
            part for part in (
                posting.get("city"),
                posting.get("state"),
                posting.get("country"),
            ) if part
        ) or ("Remote" if posting.get("telecommuting") else "N/A")
        jobs.append({
            "job_title": posting.get("title", "N/A"),
            "job_id": str(posting.get("shortcode") or posting.get("code") or ""),
            "location": location,
            "job_url": posting.get("url") or posting.get("shortlink") or "N/A",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": posting.get("employment_type") or "N/A",
            "description": "N/A",
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- iCIMS -------------------------------------------------------------------

_ICIMS_JOB_HREF = re.compile(r"/jobs/(\d+)/([^/?#]+)/job", re.I)
_ICIMS_POSTED_RE = re.compile(
    r"Posted Date\s+(.+?)(?:\(|$)",
    re.I,
)


def _icims_parse_list(html, base_url):
    """Extract (job_id, title, url) tuples from an iCIMS search results page."""
    soup = BeautifulSoup(html, "html.parser")
    found = []
    seen = set()
    for anchor in soup.select("a.iCIMS_Anchor, .iCIMS_JobsTable a, a[href*='/jobs/']"):
        href = anchor.get("href") or ""
        match = _ICIMS_JOB_HREF.search(href)
        if not match:
            continue
        job_id = match.group(1)
        if job_id in seen:
            continue
        seen.add(job_id)
        title = re.sub(r"^Job Title", "", anchor.get_text(" ", strip=True), flags=re.I).strip()
        if not title:
            title = match.group(2).replace("-", " ").strip()
        found.append((job_id, title, urljoin(base_url, href.split("?")[0])))
    return found


def _icims_detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    detail = {
        "datePosted": None,
        "employmentType": "N/A",
        "description": "N/A",
        "location": "N/A",
        "title": None,
    }
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(data, list):
            data = next((item for item in data if item.get("@type") == "JobPosting"), {})
        if data.get("@type") != "JobPosting":
            continue
        detail["datePosted"] = data.get("datePosted")
        detail["employmentType"] = data.get("employmentType") or "N/A"
        detail["description"] = _clean(data.get("description"))
        detail["title"] = data.get("title")
        locations = data.get("jobLocation") or []
        if isinstance(locations, dict):
            locations = [locations]
        parts = []
        for loc in locations:
            addr = (loc or {}).get("address") or {}
            parts.extend(
                part for part in (
                    addr.get("addressLocality"),
                    addr.get("addressRegion"),
                    addr.get("addressCountry"),
                ) if part
            )
        if parts:
            detail["location"] = ", ".join(dict.fromkeys(parts))
        break
    if not detail["datePosted"]:
        header = soup.select_one(".header")
        if header:
            match = _ICIMS_POSTED_RE.search(header.get_text(" ", strip=True))
            if match:
                try:
                    detail["datePosted"] = isoparse(match.group(1)).isoformat()
                except (TypeError, ValueError):
                    pass
    return detail


def fetch_icims_jobs(portal_host, roles, days=7, search_path="/jobs/search", max_pages=10):
    """Jobs from an iCIMS careers portal (``https://<portal_host>...``).

    ``portal_host`` is the hostname only, e.g. ``careers-adspipe.icims.com``.
    iCIMS keyword search often returns HTTP 405, so this walks the unfiltered
    listing pages (``pr`` pagination) and filters titles locally. Matching
    titles get a detail fetch for ``datePosted`` from JSON-LD.
    """
    base_url = f"https://{portal_host}"
    listings = {}
    headers = {
        **HTML_HEADERS,
        "Referer": f"{base_url}/jobs/intro",
    }
    try:
        for page in range(max_pages):
            response = requests.get(
                f"{base_url}{search_path}",
                params={"ss": "1", "in_iframe": "1", "pr": str(page)},
                headers=headers,
                timeout=30,
            )
            if response.status_code == 405 or "Human Verification" in response.text:
                raise RuntimeError(
                    f"iCIMS portal {portal_host} blocked by human verification "
                    f"(HTTP {response.status_code})"
                )
            response.raise_for_status()
            page_jobs = _icims_parse_list(response.text, base_url)
            if not page_jobs:
                break
            for job_id, title, job_url in page_jobs:
                listings.setdefault(job_id, {"title": title, "url": job_url})
            if len(page_jobs) < 5:
                break
    except Exception as exc:
        print(f"Error fetching iCIMS jobs: {exc}")
        raise

    matchers = [_role_matcher(role) for role in roles]
    matched = {
        job_id: info
        for job_id, info in listings.items()
        if any(matcher(info["title"]) for matcher in matchers)
    }

    jobs = []
    failures = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(_icims_detail, info["url"]): (job_id, info)
            for job_id, info in list(matched.items())[:120]
        }
        for future in as_completed(futures):
            job_id, info = futures[future]
            try:
                detail = future.result()
            except Exception as exc:
                failures.append(exc)
                continue
            posted = _parse_iso(detail.get("datePosted"))
            jobs.append({
                "job_title": detail.get("title") or info["title"],
                "job_id": str(job_id),
                "location": detail.get("location") or "N/A",
                "job_url": info["url"],
                "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                "employment_type": detail.get("employmentType") or "N/A",
                "description": detail.get("description") or "N/A",
                "_posted": posted,
            })
    if failures:
        print(f"Error fetching {len(failures)} iCIMS detail(s) for {portal_host}: {failures[0]}")
    return _by_role(jobs, roles, days)


# --- UKG / UltiPro job boards -----------------------------------------------

def _ukg_location(locations):
    parts = []
    for loc in locations or []:
        addr = (loc or {}).get("Address") or {}
        city = addr.get("City")
        state = ((addr.get("State") or {}).get("Code") or (addr.get("State") or {}).get("Name"))
        country = ((addr.get("Country") or {}).get("Code") or (addr.get("Country") or {}).get("Name"))
        label = loc.get("LocalizedName") or loc.get("LocalizedDescription")
        chunk = ", ".join(p for p in (city, state, country) if p) or label
        if chunk:
            parts.append(chunk)
    return ", ".join(dict.fromkeys(parts)) if parts else "N/A"


def fetch_ukg_ultipro_jobs(host, tenant, board, roles, days=7, page_size=50):
    """Jobs from a UKG/UltiPro public job board.

    ``host`` examples: ``recruiting.ultipro.com``, ``recruiting2.ultipro.com``,
    ``myhrcenter.rec.pro.ukg.net``. Searches use ``LoadSearchResults`` with a
    CSRF token from the board homepage.
    """
    base = f"https://{host}/{tenant}/JobBoard/{board}"
    session = requests.Session()
    session.headers.update(HTML_HEADERS)
    try:
        home = session.get(f"{base}/", timeout=30)
        home.raise_for_status()
    except Exception as exc:
        raise RuntimeError(f"UKG board {host}/{tenant}/{board}: {exc}") from exc

    token_match = re.search(
        r'name="__RequestVerificationToken"[^>]+value="([^"]+)"',
        home.text,
    )
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Referer": f"{base}/",
        "User-Agent": HTML_HEADERS["User-Agent"],
    }
    if token_match:
        headers["RequestVerificationToken"] = token_match.group(1)

    candidates = {}
    search_failures = []
    for role in roles:
        phrase = _search_phrase(role) or role
        try:
            response = session.post(
                f"{base}/JobBoardView/LoadSearchResults",
                json={
                    "opportunitySearch": {
                        "Top": page_size,
                        "Skip": 0,
                        "QueryString": phrase,
                        "OrderBy": [{
                            "Value": "postedDateDesc",
                            "PropertyName": "PostedDate",
                            "Ascending": False,
                        }],
                    }
                },
                headers=headers,
                timeout=30,
            )
            response.raise_for_status()
            for opportunity in response.json().get("opportunities") or []:
                opportunity_id = opportunity.get("Id")
                if not opportunity_id:
                    continue
                candidates.setdefault(opportunity_id, opportunity)
        except Exception as exc:
            search_failures.append(exc)
            print(f"Error fetching {role} jobs: {exc}")

    if not candidates and search_failures:
        raise RuntimeError(f"UKG board {host}/{tenant}/{board}: {search_failures[0]}")

    jobs = []
    for opportunity in candidates.values():
        posted = _parse_iso(opportunity.get("PostedDate"))
        job_id = str(
            opportunity.get("RequisitionNumber")
            or opportunity.get("Id")
            or ""
        )
        jobs.append({
            "job_title": opportunity.get("Title", "N/A"),
            "job_id": job_id,
            "location": _ukg_location(opportunity.get("Locations")),
            "job_url": f"{base}/OpportunityDetail?opportunityId={opportunity.get('Id')}",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "Full-time" if opportunity.get("FullTime") else "N/A",
            "description": _clean(opportunity.get("BriefDescription") or "N/A"),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- Jobvite -----------------------------------------------------------------

def _jobvite_location(job_location):
    """Flatten schema.org jobLocation into a short display string."""
    if not job_location:
        return "N/A"
    if isinstance(job_location, dict):
        job_location = [job_location]
    parts = []
    for loc in job_location:
        addr = (loc or {}).get("address") or {}
        if isinstance(addr, str):
            parts.append(addr)
            continue
        parts.extend(
            part for part in (
                addr.get("addressLocality"),
                addr.get("addressRegion"),
                addr.get("addressCountry"),
            ) if part
        )
    return ", ".join(dict.fromkeys(parts)) or "N/A"


def _jobvite_detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(data, list):
            data = next((item for item in data if item.get("@type") == "JobPosting"), {})
        if data.get("@type") != "JobPosting":
            continue
        posted = _parse_iso(data.get("datePosted"))
        return {
            "job_title": data.get("title") or "N/A",
            "location": _jobvite_location(data.get("jobLocation")),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": data.get("employmentType") or "N/A",
            "description": _clean(data.get("description")),
            "_posted": posted,
        }
    return None


def fetch_jobvite_jobs(company, roles, days=7):
    """Jobs from https://jobs.jobvite.com/<company>/jobs via list links + JobPosting JSON-LD."""
    list_url = f"https://jobs.jobvite.com/{company}/jobs"
    response = requests.get(list_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    job_ids = sorted(set(re.findall(
        rf"/{re.escape(company)}/job/([A-Za-z0-9]+)",
        response.text,
    )))
    jobs = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(
                _jobvite_detail,
                f"https://jobs.jobvite.com/{company}/job/{job_id}",
            ): job_id
            for job_id in job_ids
        }
        for future in as_completed(futures):
            job_id = futures[future]
            detail = future.result()
            if not detail:
                continue
            jobs.append({
                "job_title": detail["job_title"],
                "job_id": job_id,
                "location": detail["location"],
                "job_url": f"https://jobs.jobvite.com/{company}/job/{job_id}",
                "date_posted": detail["date_posted"],
                "employment_type": detail["employment_type"],
                "description": detail["description"],
                "_posted": detail["_posted"],
            })
    return _by_role(jobs, roles, days)


# --- Phenom Career Connect ---------------------------------------------------

def _phenom_search(widgets_url, keyword, page_size, offset):
    payload = {
        "lang": "en_us",
        "deviceType": "desktop",
        "country": "us",
        "pageName": "search-results",
        "ddoKey": "refineSearch",
        "sortBy": "",
        "subsearch": "",
        "from": offset,
        "jobs": True,
        "counts": True,
        "all_fields": ["category", "country", "state", "city", "type", "remote"],
        "size": page_size,
        "clearAll": False,
        "jdsource": "facets",
        "isSliderEnable": False,
        "pageId": "page8",
        "siteType": "external",
        "keywords": keyword,
        "global": True,
        "selected_fields_values_count": 0,
        "locationData": {},
        "k": keyword,
        "sort": "most_recent",
    }
    response = requests.post(
        widgets_url,
        json=payload,
        headers={**HEADERS, "Content-Type": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    block = response.json().get("refineSearch") or {}
    data = block.get("data") or {}
    return data.get("jobs") or [], int(block.get("totalHits") or 0)


_WORKDAY_APPLY_RE = re.compile(r"^https://[^/]+\.myworkday(?:jobs|site)\.com/")


def _phenom_workday_id(job):
    """The Workday requisition id behind a Phenom posting, or None.

    Phenom sites that front Workday carry the Workday apply link. The Workday
    scrapers store the externalPath suffix after the last "_" as job_id.
    """
    apply_url = job.get("applyUrl") or ""
    if not _WORKDAY_APPLY_RE.match(apply_url):
        return None
    path = urlparse(apply_url).path.rstrip("/")
    if path.endswith("/apply"):
        path = path[: -len("/apply")]
    tail = path.split("/")[-1]
    if "_" in tail:
        tail = tail.rsplit("_", 1)[-1]
    return tail or None


def fetch_phenom_jobs(base_url, roles, days=7, locale_path="/us/en", page_size=50,
                      max_pages=4, workday_ids=False):
    """Jobs from a Phenom Career Connect site via the public /widgets refineSearch API.

    With ``workday_ids`` a posting whose apply link points at Workday is stored
    under its Workday requisition id, so it merges with the rows the company's
    Workday scraper already wrote instead of duplicating them.
    """
    base_url = base_url.rstrip("/")
    widgets_url = f"{base_url}/widgets"
    locale_path = "/" + locale_path.strip("/")
    candidates = {}
    for role in roles:
        keyword = _search_phrase(role) or role
        try:
            for page in range(max_pages):
                jobs, total = _phenom_search(
                    widgets_url, keyword, page_size, page * page_size
                )
                for job in jobs:
                    job_id = str(job.get("jobSeqNo") or job.get("jobId") or "")
                    if job_id:
                        candidates.setdefault(job_id, job)
                if (page + 1) * page_size >= total or not jobs:
                    break
        except Exception as exc:
            print(f"Error fetching {role} jobs: {exc}")

    normalized = []
    for page_id, job in candidates.items():
        job_id = (_phenom_workday_id(job) if workday_ids else None) or page_id
        posted = _parse_iso(job.get("postedDate") or job.get("dateCreated"))
        location = (
            job.get("cityStateCountry")
            or job.get("location")
            or job.get("cityState")
            or "N/A"
        )
        normalized.append({
            "job_title": job.get("title") or "N/A",
            "job_id": job_id,
            "location": location,
            "job_url": f"{base_url}{locale_path}/job/{page_id}",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": job.get("type") or "N/A",
            "description": _clean(job.get("descriptionTeaser") or "N/A"),
            "_posted": posted,
        })
    return _by_role(normalized, roles, days)


# --- TeamTailor --------------------------------------------------------------

def fetch_teamtailor_jobs(board_host, roles, days=7):
    """Jobs from a TeamTailor careers site via its public JSON feed.

    ``board_host`` is the hostname only, e.g. ``heliocampus.teamtailor.com`` or
    ``swishanalytics.na.teamtailor.com``.
    """
    host = board_host.replace("https://", "").replace("http://", "").strip("/")
    feed_url = f"https://{host}/jobs.json"
    try:
        response = requests.get(feed_url, headers=HEADERS, timeout=30)
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise RuntimeError(f"TeamTailor board {host}: {exc}") from exc

    jobs = []
    for item in payload.get("items") or []:
        posted = _parse_iso(item.get("date_published") or item.get("date_modified"))
        job_url = item.get("url") or ""
        job_id = str(item.get("id") or "")
        if not job_id and job_url:
            job_id = urlparse(job_url).path.rstrip("/").split("/")[-1]
        jobs.append({
            "job_title": item.get("title") or "N/A",
            "job_id": job_id or job_url,
            "location": "N/A",
            "job_url": job_url or f"https://{host}/jobs",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": _clean(item.get("content_html") or item.get("content_text") or "N/A"),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- JazzHR / applytojob -----------------------------------------------------

_JAZZ_JOB_HREF = re.compile(r"/apply/([A-Za-z0-9]+)/([^/\"?#]+)")


def fetch_jazzhr_jobs(board, roles, days=7):
    """Jobs from ``https://<board>.applytojob.com/apply``.

    JazzHR public boards rarely expose a reliable ``datePosted``. Listings that
    have no date are treated as posted "now" so role matches still surface;
    boards with true dates keep them.
    """
    list_url = f"https://{board}.applytojob.com/apply/"
    try:
        response = requests.get(list_url, headers=HTML_HEADERS, timeout=30)
        response.raise_for_status()
    except Exception as exc:
        raise RuntimeError(f"JazzHR board {board}: {exc}") from exc

    soup = BeautifulSoup(response.text, "html.parser")
    now = datetime.now(timezone.utc)
    listings = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        match = _JAZZ_JOB_HREF.search(href)
        if not match:
            continue
        job_id = match.group(1)
        if job_id in seen:
            continue
        title = anchor.get_text(" ", strip=True)
        if not title or title.lower().startswith("view all"):
            continue
        seen.add(job_id)
        job_url = urljoin(list_url, href)
        listings.append((job_id, title, job_url))

    jobs = []
    for job_id, title, job_url in listings:
        posted = now
        location = "N/A"
        description = "N/A"
        try:
            detail = requests.get(job_url, headers=HTML_HEADERS, timeout=20)
            detail.raise_for_status()
            detail_soup = BeautifulSoup(detail.text, "html.parser")
            for script in detail_soup.find_all("script", {"type": "application/ld+json"}):
                try:
                    data = json.loads(script.string or "{}")
                except (TypeError, ValueError):
                    continue
                if isinstance(data, list):
                    data = next(
                        (item for item in data if item.get("@type") == "JobPosting"),
                        {},
                    )
                if data.get("@type") != "JobPosting":
                    continue
                posted = _parse_iso(data.get("datePosted")) or posted
                description = _clean(data.get("description") or description)
                loc = data.get("jobLocation")
                if isinstance(loc, dict):
                    loc = loc.get("address") or loc
                if isinstance(loc, dict):
                    location = ", ".join(
                        filter(
                            None,
                            [
                                loc.get("addressLocality"),
                                loc.get("addressRegion"),
                                loc.get("addressCountry"),
                            ],
                        )
                    ) or location
                break
        except Exception:
            pass
        jobs.append({
            "job_title": title,
            "job_id": job_id,
            "location": location,
            "job_url": job_url,
            "date_posted": posted.strftime("%Y-%m-%d"),
            "employment_type": "N/A",
            "description": description,
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


def fetch_comeet_jobs(company_uid, token, roles, days=7):
    """Jobs from Comeet's public careers API, grouped by role.

    ``company_uid`` is the Comeet company id (e.g. ``2B.001``) and ``token`` is
    the public careers-page token embedded in the hosted board HTML.
    """
    response = requests.get(
        f"https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions",
        params={"details": "true", "token": token},
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    jobs = []
    for posting in response.json() or []:
        posted = _parse_iso(posting.get("time_updated"))
        location = posting.get("location") or {}
        if isinstance(location, dict):
            parts = [
                location.get("city"),
                location.get("state"),
                location.get("country"),
            ]
            if location.get("is_remote"):
                parts.append("Remote")
            location_name = ", ".join(part for part in parts if part) or location.get("name") or "N/A"
        else:
            location_name = location or "N/A"
        details = posting.get("details") or []
        description = "N/A"
        if isinstance(details, list):
            chunks = [
                item.get("value")
                for item in details
                if isinstance(item, dict) and item.get("value")
            ]
            if chunks:
                description = _clean("\n\n".join(chunks))
        jobs.append({
            "job_title": posting.get("name", "N/A"),
            "job_id": str(posting.get("uid") or posting.get("internal_use_custom_id") or ""),
            "location": location_name,
            "job_url": (
                posting.get("url_active_page")
                or posting.get("url_comeet_hosted_page")
                or posting.get("position_url")
            ),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": posting.get("employment_type") or "N/A",
            "description": description,
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- Cornerstone OnDemand (csod) -------------------------------------------
# The career site page is a JS shell that embeds a short-lived anonymous token
# and the regional API host ("cloud"). The job search API returns the whole
# board, descriptions included, so no detail requests are needed.

_CSOD_PAGE_SIZE = 500
_CSOD_MAX_PAGES = 4
_CSOD_TOKEN_RE = re.compile(r'"token"\s*:\s*"([^"]+)"')
_CSOD_CLOUD_RE = re.compile(r'"cloud"\s*:\s*"(https://[^"]+)"')


def _csod_date(value):
    try:
        return datetime.strptime(value or "", "%m/%d/%Y").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fetch_cornerstone_jobs(tenant, roles, days=7, career_site_id=1):
    """Jobs from a Cornerstone OnDemand career site (tenant.csod.com), grouped by role."""
    site_url = f"https://{tenant}.csod.com/ux/ats/careersite/{career_site_id}/home"
    page = requests.get(site_url, params={"c": tenant}, headers=HTML_HEADERS, timeout=30)
    page.raise_for_status()
    token = _CSOD_TOKEN_RE.search(page.text)
    if not token:
        print(f"Error fetching Cornerstone board {tenant}: no search token on career page")
        return {role: [] for role in roles}
    cloud = _CSOD_CLOUD_RE.search(page.text)
    api = (cloud.group(1) if cloud else "https://us.api.csod.com/").rstrip("/")
    headers = {
        **HEADERS,
        "Authorization": f"Bearer {token.group(1)}",
        "Content-Type": "application/json",
    }

    requisitions = []
    for page_number in range(1, _CSOD_MAX_PAGES + 1):
        body = {
            "careerSiteId": career_site_id,
            "careerSitePageId": career_site_id,
            "pageNumber": page_number,
            "pageSize": _CSOD_PAGE_SIZE,
            "cultureId": 1,
            "cultureName": "en-US",
            "searchText": "",
            "states": [],
            "countryCodes": [],
            "cities": [],
            "placeID": "",
            "radius": None,
            "postingsWithinDays": None,
            "customFieldCheckboxKeys": [],
            "customFieldDropdowns": [],
            "customFieldRadios": [],
        }
        response = requests.post(
            f"{api}/rec-job-search/external/jobs", json=body, headers=headers, timeout=30
        )
        response.raise_for_status()
        data = response.json().get("data") or {}
        rows = data.get("requisitions") or []
        requisitions.extend(rows)
        if len(rows) < _CSOD_PAGE_SIZE or len(requisitions) >= (data.get("totalCount") or 0):
            break

    jobs = []
    seen = set()
    for row in requisitions:
        requisition_id = row.get("requisitionId")
        if requisition_id is None or requisition_id in seen:
            continue
        seen.add(requisition_id)
        posted = _csod_date(row.get("postingEffectiveDate"))
        locations = []
        for loc in row.get("locations") or []:
            name = ", ".join(
                part for part in (loc.get("city"), loc.get("state"), loc.get("country")) if part
            )
            if name and name not in locations:
                locations.append(name)
        jobs.append({
            "job_title": (row.get("displayJobTitle") or "N/A").strip(),
            "job_id": str(requisition_id),
            "location": ("; ".join(locations) if locations else "N/A")[:255],
            "job_url": (
                f"https://{tenant}.csod.com/ux/ats/careersite/{career_site_id}"
                f"/home/requisition/{requisition_id}?c={tenant}"
            ),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": _clean(row.get("externalDescription")),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)


# --- ADP Workforce Now ------------------------------------------------------
# The public career-center API lists requisitions newest first, a page at a
# time; descriptions come from the per-requisition detail call.

_ADP_URL = "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions"


def fetch_adp_jobs(cid, roles, days=7, cc_id=None):
    """Jobs from an ADP Workforce Now career center grouped by role."""
    params = {"cid": cid, "lang": "en_US"}
    if cc_id:
        params["ccId"] = cc_id
    postings = []
    while len(postings) < 1000:
        response = requests.get(
            _ADP_URL,
            params={**params, "$top": 20, "$skip": len(postings)},
            headers=HEADERS,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        page = data.get("jobRequisitions") or []
        postings.extend(page)
        if not page or len(postings) >= (data.get("meta") or {}).get("totalNumber", 0):
            break

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    jobs, item_ids = [], {}
    for posting in postings:
        posted = _parse_iso(posting.get("postDate"))
        fields = (posting.get("customFieldGroup") or {}).get("stringFields") or []
        external_id = next(
            (f.get("stringValue") for f in fields
             if (f.get("nameCode") or {}).get("codeValue") == "ExternalJobID"),
            None,
        ) or posting.get("itemID")
        locations = [
            (place.get("nameCode") or {}).get("shortName", "").strip()
            for place in posting.get("requisitionLocations") or []
        ]
        link = {**params, "jobId": external_id}
        jobs.append({
            "job_title": posting.get("requisitionTitle", "N/A"),
            "job_id": posting.get("itemID"),
            "location": "; ".join(name for name in locations if name) or "N/A",
            "job_url": "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?"
            + "&".join(f"{key}={value}" for key, value in link.items()),
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": (posting.get("workLevelCode") or {}).get("shortName", "N/A"),
            "description": "N/A",
            "_posted": posted,
        })
        item_ids[jobs[-1]["job_id"]] = posting.get("itemID")

    matchers = [_role_matcher(role) for role in roles]
    for job in jobs:
        if not job["_posted"] or job["_posted"].date() < cutoff:
            continue
        if not any(matcher(job["job_title"]) for matcher in matchers):
            continue
        try:
            detail = requests.get(
                f"{_ADP_URL}/{item_ids[job['job_id']]}",
                params=params,
                headers=HEADERS,
                timeout=30,
            )
            detail.raise_for_status()
            description = detail.json().get("requisitionDescription")
            if description:
                job["description"] = _clean(description)
        except (requests.RequestException, ValueError) as exc:
            print(f"Error fetching ADP detail for {job['job_url']}: {exc}")
    return _by_role(jobs, roles, days)


# --- Paylocity --------------------------------------------------------------
# A Paylocity job board embeds its openings as window.pageData in the page.

def fetch_paylocity_jobs(board_id, roles, days=7):
    """Jobs from https://recruiting.paylocity.com/recruiting/jobs/All/<id>."""
    response = requests.get(
        f"https://recruiting.paylocity.com/recruiting/jobs/All/{board_id}",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    found = re.search(r"window\.pageData\s*=\s*(\{.*?\});\s*</script>", response.text, re.S)
    if not found:
        raise RuntimeError(f"Paylocity board {board_id}: no job data in the page")

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    matchers = [_role_matcher(role) for role in roles]
    jobs = []
    for posting in json.loads(found.group(1)).get("Jobs") or []:
        if posting.get("IsInternal"):
            continue
        posted = _parse_iso(posting.get("PublishedDate"))
        job = {
            "job_title": posting.get("JobTitle", "N/A"),
            "job_id": str(posting.get("JobId")),
            "location": posting.get("LocationName") or "N/A",
            "job_url": f"https://recruiting.paylocity.com/Recruiting/Jobs/Details/{posting.get('JobId')}",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": "N/A",
            "_posted": posted,
        }
        jobs.append(job)
        if not posted or posted.date() < cutoff:
            continue
        if not any(matcher(job["job_title"]) for matcher in matchers):
            continue
        try:
            detail = requests.get(job["job_url"], headers=HEADERS, timeout=30)
            detail.raise_for_status()
            body = BeautifulSoup(detail.text, "html.parser").select_one(".job-preview-details")
            if body:
                job["description"] = _clean(str(body))
        except requests.RequestException as exc:
            print(f"Error fetching Paylocity detail for {job['job_url']}: {exc}")
    return _by_role(jobs, roles, days)


# --- Avature ----------------------------------------------------------------
# Avature career sites (jobs.siemens.com, careers.mt.com, ...) list openings at
# <site>/SearchJobs and show each at .../JobDetail/<slug>/<id>. Their RSS feed
# returns only the 20 oldest matches, so read the HTML pages instead and fall
# back to the feed only on sites that render the list with JavaScript.

_AVATURE_GENERIC = re.compile(r"^(learn more|apply|apply now|share.*|view job|read more|details)$", re.I)


def _avature_id(href):
    found = re.search(r"/JobDetail/(?:[^/?#]*/)?(\d+)(?:[/?#]|$)", href)
    return found.group(1) if found else None


def _avature_search(search_url, keyword, max_pages):
    found = {}
    for _ in range(max_pages):
        response = requests.get(
            search_url,
            params={"search": keyword, "jobOffset": len(found)},
            headers=HTML_HEADERS,
            timeout=30,
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        before = len(found)
        for link in soup.find_all("a", href=True):
            href = link["href"]
            job_id = _avature_id(href)
            title = link.get_text(" ", strip=True)
            if not job_id or href.startswith("mailto:") or not title or _AVATURE_GENERIC.match(title):
                continue
            found.setdefault(job_id, {"title": title, "url": urljoin(response.url, href)})
        if len(found) == before:
            break
    if found:
        return found

    feed = requests.get(
        search_url.rstrip("/") + "/feed/",
        params={"search": keyword},
        headers=HTML_HEADERS,
        timeout=30,
    )
    feed.raise_for_status()
    for item in re.findall(r"<item>(.*?)</item>", feed.text, re.S):
        title = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
        link = re.search(r"<link>(.*?)</link>", item, re.S)
        pub = re.search(r"<pubDate>(.*?)</pubDate>", item, re.S)
        job_id = _avature_id(link.group(1).strip()) if link else None
        if job_id and title:
            found.setdefault(job_id, {
                "title": title.group(1).strip(),
                "url": link.group(1).strip(),
                "pub": pub.group(1).strip() if pub else None,
            })
    return found


def _avature_detail(url):
    response = requests.get(url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    detail = {}
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            detail["posted"] = _parse_iso(data.get("datePosted"))
            detail["description"] = data.get("description")
            places = data.get("jobLocation") or []
            for place in places if isinstance(places, list) else [places]:
                address = (place or {}).get("address") or {}
                parts = [address.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")]
                text = ", ".join(p for p in parts if isinstance(p, str) and p.strip())
                if text:
                    detail["location"] = text
                    break
    fields = soup.select(".article__content__view__field")
    for field in fields:
        label = field.select_one(".article__content__view__field__label")
        value = field.select_one(".article__content__view__field__value")
        if not label or not value:
            continue
        name = label.get_text(" ", strip=True).lower()
        text = value.get_text(" ", strip=True)
        if not detail.get("posted") and "posted" in name:
            try:
                detail["posted"] = parsedate(text).replace(tzinfo=timezone.utc)
            except (ValueError, OverflowError):
                pass
        elif not detail.get("location") and "location" in name and text:
            detail["location"] = text
    if not detail.get("location"):
        places = [p.get_text(" ", strip=True) for p in soup.select(".article__header--locations p")]
        if any(places):
            detail["location"] = "; ".join(p for p in places if p)
    if not detail.get("description") and fields:
        detail["description"] = " ".join(f.get_text(" ", strip=True) for f in fields)
    return detail


def fetch_avature_jobs(search_url, roles, days=7, max_pages=3):
    """Jobs from an Avature SearchJobs page (e.g. https://jobs.siemens.com/en_US/externaljobs/SearchJobs)."""
    candidates = {}
    for role in roles:
        keyword = _search_phrase(role) or role
        try:
            for job_id, item in _avature_search(search_url, keyword, max_pages).items():
                candidates.setdefault(job_id, item)
        except requests.RequestException as exc:
            print(f"Error fetching {role} jobs: {exc}")

    matchers = [_role_matcher(role) for role in roles]
    wanted = {k: v for k, v in candidates.items() if any(m(v["title"]) for m in matchers)}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()

    def build(job_id, item):
        posted = None
        if item.get("pub"):
            try:
                posted = parsedate_to_datetime(item["pub"]).astimezone(timezone.utc)
            except (TypeError, ValueError):
                posted = None
            if posted and posted.date() < cutoff:
                return None
        try:
            detail = _avature_detail(item["url"])
        except requests.RequestException as exc:
            print(f"Error fetching Avature detail for {item['url']}: {exc}")
            detail = {}
        posted = posted or detail.get("posted")
        # Some sites (Deloitte) put the closing date in datePosted; a date in
        # the future is not a posting date.
        if posted and posted > datetime.now(timezone.utc) + timedelta(days=1):
            posted = None
        return {
            "job_title": item["title"],
            "job_id": job_id,
            "location": detail.get("location") or "N/A",
            "job_url": item["url"],
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": _clean(detail.get("description")) if detail.get("description") else "N/A",
            "_posted": posted,
        }

    # Few workers: Deloitte's firewall refuses an IP that requests too fast.
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [job for job in pool.map(lambda kv: build(*kv), wanted.items()) if job]
    return _by_role(jobs, roles, days)


# --- m-cloud (Jibe/Hodes "cws" WordPress career sites) ------------------------
# Sites such as careers.clevelandcliffs.com and careers.whitecastle.com load
# their openings from jobsapi-internal.m-cloud.io; the org id is the "org" in
# the page's cws_opts.

_MCLOUD_URL = "https://jobsapi-internal.m-cloud.io/api/job"


def fetch_mcloud_jobs(org_id, roles, days=7, page_size=100, max_jobs=2000):
    """Jobs from an m-cloud organization, newest first, grouped by role."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    jobs = []
    while len(jobs) < max_jobs:
        response = requests.get(
            _MCLOUD_URL,
            params={
                "Organization": org_id,
                "sortfield": "open_date",
                "sortorder": "descending",
                "Limit": page_size,
                "offset": len(jobs) + 1,  # 1-based record offset
            },
            headers=HEADERS,
            timeout=30,
        )
        response.raise_for_status()
        page = response.json().get("queryResult") or []
        for posting in page:
            posted = _parse_iso(posting.get("open_date"))
            place = ", ".join(
                part for part in (posting.get("primary_city"), posting.get("primary_state"),
                                  posting.get("primary_country")) if part
            )
            jobs.append({
                "job_title": posting.get("title") or "N/A",
                "job_id": str(posting.get("ref") or posting.get("id")),
                "location": place or "N/A",
                "job_url": posting.get("url") or posting.get("seo_url") or "N/A",
                "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                "employment_type": posting.get("employment_type") or "N/A",
                "description": _clean(posting.get("description")),
                "_posted": posted,
            })
        oldest = jobs[-1]["_posted"] if jobs else None
        if len(page) < page_size or (oldest and oldest.date() < cutoff):
            break
    return _by_role(jobs, roles, days)
