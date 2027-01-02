#!/usr/bin/env python3
"""Pre-flight check for queued jobs, before the apply agent spends a run on them. Read-only, stdlib only.

Why (his own Applied Jobs, Nov 19 - Dec 25, 387 rows): 217 rows ended SKIPPED after the agent opened them
(117 citizenship/clearance/no sponsorship, 51 duplicate or applied before, 35 closed/404, 14 company limits),
and parks were mostly login walls (20) and outages (8). Most of that is knowable from the public posting first.

Input: CSV or JSON rows with url, notes (New Jobs format) + Applied Jobs export (JSON list of dicts).
Output: one line per job: verdict (GO / SKIP / CHECK) and reason. Never writes to the sheet.
usage: python3 -I preflight.py queue.json applied.json out.csv [--offline]
"""
import json, re, sys, csv, time, html, datetime as dt, urllib.request, urllib.error
from urllib.parse import urlparse, parse_qs

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept": "text/html,application/json;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
CITIZEN = re.compile(r"\b(u\.?s\.? citizens?(hip)? (is |are )?(only|required)|must be (a )?u\.?s\.? citizen|citizenship (is )?required|"
                     r"(active|current|ability to obtain|must (hold|have|possess)) (an? )?(dod |u\.?s\.? )?(secret|top secret|ts/sci|ts|public trust)( security)? clearance|"
                     r"clearance (is )?required|ts/sci|polygraph|green card holders? only|usc/gc|gc/usc|us citizens? or (green card|permanent residents?) only)\b", re.I)
NO_SPONSOR = re.compile(r"\b((not|unable to|cannot|can't|won'?t|will not|does not|do not|is not able to)\s+(be able to\s+)?(offer|provide|support|sponsor)\w*\s+(\w+\s+){0,4}?(visa|sponsorship|h-?1b)|"
                        r"without (the )?(need for )?(current or future |now or in the future )?(employer |visa )?sponsorship|"
                        r"no (visa |h-?1b )?sponsorship|not eligible for (visa )?sponsorship|sponsorship (is )?not (available|offered|provided))\b", re.I)
OPT_OK = re.compile(r"\b(opt|cpt|stem opt|f-?1)\b.{0,40}\b(welcome|accepted|eligible|ok)\b|\bwill sponsor\b|\bsponsorship (is )?available\b", re.I)
CLOSED = re.compile(r"(no longer (accepting|available|open)|position (has been )?(filled|closed)|job (is )?(closed|expired|not found)|"
                    r"this (job|posting|position) (is no longer|has (been )?(expired|removed|closed))|page (you'?re looking for )?(doesn'?t|does not) exist|"
                    r"requisition (is )?closed|not accepting applications)", re.I)
LOGIN_WALL = re.compile(r"amazon\.jobs|metacareers|google\.com/about/careers|taleo\.net|successfactors|brassring|icims\.com|ultipro|paylocity|kula\.ai", re.I)
LIMITS = {"google": (3, 30, "Google allows 3 applications in 30 days"), "amazon": (10, 3650, "Amazon allows 10 active applications")}

def norm(s): return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(inc|llc|ltd|corp|co|company|group|the)\b", "", str(s or "").lower()))
TRACKING = re.compile(r"^(utm_.*|gh_src|ref|referer|referrer|source|src|lever-(source|origin|via)|fbclid|gclid|msclkid|trk|trackingid)$", re.I)

def nurl(u):
    """Link key: no fragment, tracking parameters or trailing slash. Other query parameters stay, because many
    sites keep the job id there (?gh_jid=, item?id=, ?jobId=), and cutting them made different jobs look alike."""
    p = urlparse(str(u or "").strip().lower())
    q = "&".join(sorted(f"{k}={v[0]}" for k, v in parse_qs(p.query, keep_blank_values=True).items() if not TRACKING.match(k)))
    if not p.netloc:
        return str(u or "").strip().lower().rstrip("/")
    return f"{p.scheme}://{p.netloc}{p.path.rstrip('/')}" + ("?" + q if q else "")

def get(url, data=None, timeout=20):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={**UA, **({"Content-Type": "application/json"} if data is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(600_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)[:100]

def fetch_text(url):
    """Returns (http_status, text) using the ATS's public JSON where there is one."""
    p = urlparse(url); h = p.netloc.lower(); parts = [x for x in p.path.split("/") if x]
    m = re.search(r"greenhouse\.io", h)
    if m:
        q = parse_qs(p.query); board = q.get("for", [None])[0] or (parts[0] if parts and parts[0] != "embed" else None)
        jid = q.get("token", [None])[0] or next((x for x in reversed(parts) if x.isdigit()), None)
        if board and jid:
            s, t = get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{jid}")
            return s, html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t)))
    if "ashbyhq.com" in h and len(parts) >= 2:
        s, t = get(f"https://api.ashbyhq.com/posting-api/job-board/{parts[0]}?includeCompensation=false")
        if s == 200:
            try:
                job = next((j for j in json.loads(t).get("jobs", []) if parts[1] in (j.get("id", ""), j.get("jobUrl", ""))
                            or parts[1] in j.get("jobUrl", "")), None)
            except ValueError: job = None
            return (200, job.get("descriptionPlain", "")) if job else (404, "")
        return s, ""
    if "lever.co" in h and len(parts) >= 2:
        s, t = get(f"https://api.lever.co/v0/postings/{parts[0]}/{parts[1]}")
        try: return s, json.loads(t).get("descriptionPlain", "") + " " + " ".join(x.get("content", "") for x in json.loads(t).get("lists", []))
        except ValueError: return s, ""
    if "smartrecruiters.com" in h and len(parts) >= 2:
        pid = parts[1].split("-")[0]
        s, t = get(f"https://api.smartrecruiters.com/v1/companies/{parts[0]}/postings/{pid}")
        try:
            sec = json.loads(t).get("jobAd", {}).get("sections", {})
            return s, html.unescape(re.sub(r"<[^>]+>", " ", " ".join(v.get("text", "") for v in sec.values() if isinstance(v, dict))))
        except ValueError: return s, ""
    if "oraclecloud.com" in h and "/job/" in p.path:
        m = re.search(r"/sites/([^/]+)/job/(\d+)", p.path)
        if m:
            api = (f"https://{h}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
                   f"&finder=ById;Id=%22{m.group(2)}%22,siteNumber={m.group(1)}")
            s, t = get(api)
            try:
                it = (json.loads(t).get("items") or [{}])[0]
                txt = " ".join(str(it.get(k) or "") for k in ("ExternalDescriptionStr", "ExternalQualificationsStr", "ExternalResponsibilitiesStr", "ShortDescriptionStr"))
                return (s if it else 404), html.unescape(re.sub(r"<[^>]+>", " ", txt))
            except ValueError: return s, ""
    gh = parse_qs(p.query).get("gh_jid", [None])[0]
    if gh and "greenhouse.io" not in h:
        label = h.split(".")[-2] if h.count(".") >= 1 else h
        for board in dict.fromkeys([label, label.replace("-", ""), re.sub(r"(tech|careers|jobs|hq|inc)$", "", label)]):
            s, t = get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{gh}")
            if s == 200: return s, html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t)))
        return 0, ""
    if "myworkdayjobs.com" in h and "/job/" in p.path:
        tenant = h.split(".")[0]; site = parts[1] if re.match(r"^[a-z]{2}-[A-Z]{2}$", parts[0] if parts else "") else parts[0]
        rest = p.path.split("/job/", 1)[1]
        s, t = get(f"https://{h}/wday/cxs/{tenant}/{site}/job/{rest}")
        try:
            info = json.loads(t).get("jobPostingInfo", {})
            return s, re.sub(r"<[^>]+>", " ", html.unescape(info.get("jobDescription", ""))) + (" no longer accepting applications" if info.get("canApply") is False else "")
        except ValueError: return s, ""
    s, t = get(url)
    return s, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html.unescape(t))))

QUESTION = re.compile(r"(?:^|(?<=[.!?])\s+)(are|will|do|does|can|have|would|is)\s+you\b[^?]{0,300}\?", re.I)
def statements(text):
    """Drops application-form questions ("Are you authorized ... without sponsorship now or in the future?"),
    which nearly every US form asks and which say nothing about whether this employer sponsors."""
    return QUESTION.sub(" ", text or "")

def judge(row, text, status, hist_urls, hist_ct, today):
    url, notes = row.get("url", ""), row.get("notes", "")
    head = notes.split("| from email:")[0]
    parts = [x.strip() for x in re.split(r"\s+·\s+", head) if x.strip()]
    rated = bool(parts) and "★" in parts[0]  # Glassdoor: "Company 3.6 ★ · Title · Place"
    title = (parts[1] if rated and len(parts) > 1 else
             re.sub(r"\s*Applied \d\d-\d\d \?$", "", parts[0]) if parts else row.get("title", ""))
    company = row.get("company") or (re.sub(r"\s*\d\.\d\s*★", "", parts[0]) if parts and "★" in parts[0] else (parts[1].split(" • ")[0] if len(parts) > 1 else ""))
    if re.search(r"Applied \d\d-\d\d", notes): return "SKIP", "job alert says you already applied"
    if nurl(url) in hist_urls: return "SKIP", "same link already in Applied Jobs"
    if company and title and (norm(company), norm(title)) in hist_ct: return "SKIP", "same company and title already in Applied Jobs"
    for key, (cap, days, why) in LIMITS.items():
        if key in url.lower() or key == norm(company):
            # Amazon's cap is on active applications, so rejected ones don't count there.
            n = sum(1 for v in hist_ct.values() if key in v[0] and (today - v[1]).days <= days
                    and not (key == "amazon" and len(v) > 2 and str(v[2]).upper() == "REJECTED"))
            if n >= cap: return "SKIP", f"{why}; {n} in the window"
    if status in (404, 410): return "SKIP", "posting is gone (HTTP %d)" % status
    if text and CLOSED.search(text): return "SKIP", "posting says it is closed"
    text = statements(text)
    if text and CITIZEN.search(text): return "SKIP", "posting needs US citizenship or a clearance: " + CITIZEN.search(text).group(0)[:60]
    if text and NO_SPONSOR.search(text) and not OPT_OK.search(text): return "SKIP", "posting says no sponsorship: " + NO_SPONSOR.search(text).group(0)[:60]
    if LOGIN_WALL.search(url): return "CHECK", "site needs a sign-in; agent parks these most often"
    if status == 0 or (status and status >= 400): return "CHECK", f"could not read the posting (HTTP {status})"
    if not text or len(text) < 400: return "CHECK", "posting text not readable without a browser"
    return "GO", "readable, open, no citizenship or sponsorship block found"

def main():
    queue = json.load(open(sys.argv[1])); applied = json.load(open(sys.argv[2])); out = sys.argv[3]; offline = "--offline" in sys.argv
    today = dt.date.today(); hist_urls, hist_ct = set(), {}
    for a in applied:
        if str(a.get("Status", "")).upper() not in ("APPLIED", "APPLIED BEFORE", "UNDER REVIEW", "REJECTED"): continue
        hist_urls.add(nurl(a.get("Job URL")))
        try: d = dt.date.fromisoformat(str(a.get("Date"))[:10])
        except ValueError: d = today
        hist_ct[(norm(a.get("Company")), norm(a.get("Title")))] = (norm(a.get("Company")), d, str(a.get("Status", "")))
    res = []
    for r in queue:
        if str(r.get("status", "New")) not in ("New", ""): continue
        s, t = (None, r.get("description", "")) if offline else fetch_text(r["url"])
        v, why = judge(r, t, s, hist_urls, hist_ct, today)
        res.append({"row": r.get("row", ""), "verdict": v, "reason": why, "http": s, "url": r["url"][:200]})
        if not offline: time.sleep(1.5)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["row", "verdict", "reason", "http", "url"]); w.writeheader(); w.writerows(res)
    from collections import Counter
    print(Counter(x["verdict"] for x in res))

if __name__ == "__main__":
    main()
