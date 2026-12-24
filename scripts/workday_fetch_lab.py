"""Workday fetch lab: which way of asking Workday gets refused least from this server.

Read-only. Touches no database, no tracker settings and no running service. It
only sends Workday the same kind of requests the tracker already sends, slowly.

The Workday lane (app/workday_lane.py) gets about 1 clean visit in 3 from the
Oracle server. This lab runs several fetch "variants" against the same sample
of real boards, interleaved in random order so every variant sees the same
conditions, and reports how often each one is refused.

Variants (each visit = one role search, then up to --details job pages):

  requests_lane   python requests + the lane's browser headers, HTML job pages
                  (what the lane does today: the baseline)
  requests_warm   python requests session: opens the board page first (cookies,
                  CSRF token), searches with them, job details from Workday's
                  own JSON instead of the HTML page
  curl_lane       system curl (its own TLS, HTTP/2), otherwise like requests_lane
  cffi_lane       curl_cffi posing as Chrome (Chrome's TLS and HTTP/2), otherwise
                  like requests_lane; needs the curl_cffi package
  cffi_warm       curl_cffi posing as Chrome + requests_warm's pattern

Usage:
  python workday_fetch_lab.py boards --scrapers-dir /home/ubuntu/job-tracker/app/scrapers --sample 30 > boards.json
  python workday_fetch_lab.py run --boards boards.json --out results.jsonl
  python workday_fetch_lab.py report results.jsonl

A request counts as refused when Workday answers 429/403, or sends a
"security check" / captcha page, or HTML where JSON was expected. After any
refusal the lab rests --rest seconds before the next request (like the lane),
so one refusal does not cascade into the next variant's visit.
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
SEC_CH = {
    "sec-ch-ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}
QUERIES = ["Data Scientist", "Machine Learning Engineer"]
CXS_RE = re.compile(
    r"https://([A-Za-z0-9.-]*myworkday(?:jobs|site)\.com)/wday/cxs/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/jobs")
BLOCK_MARKERS = ("security check", "captcha", "access denied", "request blocked",
                 "are you a robot", "unusual traffic", "cf-chl", "incapsula")
ALL_VARIANTS = ["requests_lane", "requests_warm", "curl_lane", "cffi_lane", "cffi_warm"]


# ---------------------------------------------------------------------------
# Boards
# ---------------------------------------------------------------------------
def board_from_source(name, text):
    """One board config from a scraper module's source, or None."""
    m = CXS_RE.search(text)
    if not m:
        return None
    host, tenant, site = m.groups()
    origin = f"https://{host}"
    if host.endswith("myworkdaysite.com"):
        page = f"{origin}/en-US/recruiting/{tenant}/{site}"
    else:
        page = f"{origin}/en-US/{site}"
    return {"board": name, "host": host, "tenant": tenant, "site": site,
            "api": f"{origin}/wday/cxs/{tenant}/{site}/jobs", "page": page}


def find_boards(scrapers_dir):
    boards, seen = [], set()
    for path in sorted(Path(scrapers_dir).glob("*.py")):
        if path.name.startswith("_"):
            continue
        cfg = board_from_source(path.stem, path.read_text(encoding="utf-8", errors="ignore"))
        if cfg and cfg["api"] not in seen:
            seen.add(cfg["api"])
            boards.append(cfg)
    return boards


def sample_boards(boards, n, seed):
    """A random sample, so data centers (wd1, wd5, ...) show up about as often as in the lane."""
    picked = list(boards)
    random.Random(seed).shuffle(picked)
    return picked[:n]


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------
def classify(status, ctype, body, want_json):
    """'ok', 'refused' (429), 'blocked' (403 / bot page) or 'error'."""
    low = (body or "")[:4000].lower()
    if status == 429:
        return "refused"
    if status == 403 or (status == 200 and any(m in low for m in BLOCK_MARKERS)
                         and "jobpostings" not in low and "jobpostinginfo" not in low):
        return "blocked"
    if status != 200:
        return "error"
    if want_json:
        try:
            json.loads(body)
        except ValueError:
            return "blocked" if "html" in (ctype or "").lower() else "error"
    return "ok"


# ---------------------------------------------------------------------------
# Transports: each returns (status, headers_lower, body_text)
# ---------------------------------------------------------------------------
class RequestsClient:
    def __init__(self, session=True):
        import requests
        self.requests = requests
        self.s = requests.Session() if session else None

    def send(self, method, url, headers, data=None):
        fn = self.s.request if self.s else self.requests.request
        r = fn(method, url, headers=headers, data=data, timeout=30, allow_redirects=True)
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.text

    def cookie(self, name):
        return self.s.cookies.get(name) if self.s else None


class CffiClient:
    def __init__(self):
        from curl_cffi import requests as cr
        self.s = cr.Session(impersonate="chrome")

    def send(self, method, url, headers, data=None):
        r = self.s.request(method, url, headers=headers, data=data, timeout=30, allow_redirects=True)
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.text

    def cookie(self, name):
        try:
            return self.s.cookies.get(name)
        except Exception:
            return None


class CurlClient:
    """System curl, one process per request, with a cookie jar per visit."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="wdlab-curl-")
        self.jar = os.path.join(self.dir, "jar")

    def send(self, method, url, headers, data=None):
        hdr = os.path.join(self.dir, "h")
        out = os.path.join(self.dir, "b")
        cmd = ["curl", "-sS", "--compressed", "-L", "--max-time", "30",
               "-b", self.jar, "-c", self.jar, "-D", hdr, "-o", out,
               "-w", "%{http_code}", "-X", method, url]
        if urlparse(url).scheme == "https":
            cmd.insert(1, "--http2")
        for k, v in headers.items():
            cmd += ["-H", f"{k}: {v}"]
        if data is not None:
            cmd += ["--data-binary", "@-"]
        done = subprocess.run(cmd, input=(data or "").encode(), capture_output=True, timeout=60)
        code = int((done.stdout or b"0").decode().strip()[-3:] or 0)
        heads = {}
        try:
            for line in Path(hdr).read_text(errors="ignore").splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    heads[k.strip().lower()] = v.strip()
        except OSError:
            pass
        try:
            body = Path(out).read_text(errors="ignore")
        except OSError:
            body = ""
        if code == 0:
            raise RuntimeError((done.stderr or b"").decode(errors="ignore").strip()[:200] or "curl failed")
        return code, heads, body

    def cookie(self, name):
        try:
            for line in Path(self.jar).read_text(errors="ignore").splitlines():
                parts = line.split("\t")
                if len(parts) >= 7 and parts[5] == name:
                    return parts[6]
        except OSError:
            pass
        return None

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Headers
# ---------------------------------------------------------------------------
def lane_headers(board, kind):
    """What the lane's adapter sends today (app.scrapers.browser_headers_for_workday)."""
    origin = f"https://{board['host']}"
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Referer": board["page"]}
    if kind == "search":
        h.update({"Accept": "application/json", "Content-Type": "application/json", "Origin": origin})
    else:
        h["Accept"] = "*/*"
    return h


def browser_headers(board, kind, client=None):
    """What Chrome sends from the board's own page."""
    origin = f"https://{board['host']}"
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", **SEC_CH}
    if kind == "page":
        h.update({"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,"
                            "image/webp,*/*;q=0.8",
                  "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
                  "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1", "Upgrade-Insecure-Requests": "1"})
        return h
    h.update({"Accept": "application/json", "Referer": board["page"],
              "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin"})
    if kind == "search":
        h.update({"Content-Type": "application/json", "Origin": origin})
    token = client.cookie("CALYPSO_CSRF_TOKEN") if client else None
    if token:
        h["X-CALYPSO-CSRF-TOKEN"] = token
    return h


# ---------------------------------------------------------------------------
# One visit
# ---------------------------------------------------------------------------
VARIANTS = {
    # name: (client factory, header style, warm-up, detail source)
    "requests_lane": (lambda: RequestsClient(session=False), "lane", False, "html"),
    "requests_warm": (lambda: RequestsClient(session=True), "browser", True, "json"),
    "curl_lane": (CurlClient, "lane", False, "html"),
    "cffi_lane": (CffiClient, "lane", False, "html"),
    "cffi_warm": (CffiClient, "browser", True, "json"),
}


def available_variants(names):
    ok, missing = [], []
    for n in names:
        if n.startswith("cffi"):
            try:
                import curl_cffi  # noqa: F401
            except ImportError:
                missing.append(n)
                continue
        if n.startswith("curl") and not shutil.which("curl"):
            missing.append(n)
            continue
        ok.append(n)
    return ok, missing


class Pacer:
    """One Workday request at a time, at least ``gap`` seconds apart; rests after a refusal."""

    def __init__(self, gap, rest, sleep=time.sleep, clock=time.time):
        self.gap, self.rest, self.sleep, self.clock = gap, rest, sleep, clock
        self.next_at = 0.0

    def wait(self):
        delay = self.next_at - self.clock()
        if delay > 0:
            self.sleep(delay)

    def done(self, outcome):
        self.next_at = self.clock() + (self.rest if outcome in ("refused", "blocked") else self.gap)


def detail_url(board, external_path, source):
    origin = f"https://{board['host']}"
    if source == "json":
        return f"{origin}/wday/cxs/{board['tenant']}/{board['site']}{external_path}"
    return board["page"] + external_path


def visit(board, variant, query, details, pacer, rewrite=None, log=None):
    """Run one visit; returns its record (and the per-request rows in ``requests``)."""
    factory, style, warm, source = VARIANTS[variant]
    client = factory()
    reqs = []

    def go(kind, method, url, headers, data=None, want_json=False):
        real = url
        if rewrite:
            p = urlparse(url)
            url = rewrite.rstrip("/") + p.path + (("?" + p.query) if p.query else "")
        pacer.wait()
        t0 = time.time()
        try:
            status, heads, body = client.send(method, url, headers, data)
            outcome = classify(status, heads.get("content-type"), body, want_json)
        except Exception as exc:  # network trouble is an error, not a refusal
            status, heads, body, outcome = 0, {}, "", "error"
            heads["x-lab-error"] = str(exc)[:200]
        pacer.done(outcome)
        row = {"kind": kind, "status": status, "outcome": outcome,
               "ms": int((time.time() - t0) * 1000), "url": real,
               "server": heads.get("server"), "retry_after": heads.get("retry-after"),
               "note": heads.get("x-lab-error") or (
                   re.sub(r"\s+", " ", body[:120]) if outcome != "ok" else None)}
        reqs.append(row)
        if log:
            log(f"    {variant:14s} {kind:7s} {status} {outcome}")
        return outcome, body

    def hdrs(kind):
        return lane_headers(board, kind) if style == "lane" else browser_headers(board, kind, client)

    postings = []
    try:
        if warm:
            outcome, _ = go("page", "GET", board["page"], browser_headers(board, "page"))
        payload = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": query})
        outcome, body = go("search", "POST", board["api"], hdrs("search"), payload, want_json=True)
        if outcome == "ok":
            try:
                postings = json.loads(body).get("jobPostings") or []
            except ValueError:
                postings = []
            for posting in postings[:details]:
                path = posting.get("externalPath")
                if not path:
                    continue
                want = source == "json"
                o, b = go("detail", "GET", detail_url(board, path, source), hdrs("detail"), want_json=want)
                if o == "ok" and not want and "ld+json" not in b:
                    reqs[-1]["note"] = "page without JSON-LD"
                if o != "ok":
                    break
    finally:
        if hasattr(client, "close"):
            client.close()
    refused = any(r["outcome"] in ("refused", "blocked") for r in reqs)
    errored = any(r["outcome"] == "error" for r in reqs)
    return {"at": round(time.time()), "board": board["board"], "host": board["host"],
            "variant": variant, "query": query,
            "result": "refused" if refused else ("error" if errored else "clean"),
            "postings": len(postings), "requests": reqs}


def run(boards, variants, rounds, details, gap, rest, out, seed, rewrite=None,
        stop_at=None, log=print):
    rng = random.Random(seed)
    pacer = Pacer(gap, rest)
    n = 0
    with open(out, "a", encoding="utf-8") as fh:
        for rnd in range(rounds):
            order = list(boards)
            rng.shuffle(order)
            for i, board in enumerate(order):
                vs = list(variants)
                rng.shuffle(vs)
                for v in vs:
                    if stop_at and time.time() >= stop_at:
                        log("time limit reached, stopping")
                        return n
                    query = QUERIES[(i + rnd) % len(QUERIES)]
                    rec = visit(board, v, query, details, pacer, rewrite=rewrite, log=log)
                    rec["round"] = rnd
                    fh.write(json.dumps(rec) + "\n")
                    fh.flush()
                    n += 1
                    log(f"[{time.strftime('%H:%M:%S')}] r{rnd} {board['board']:22s} {v:14s} "
                        f"{rec['result']:7s} postings={rec['postings']}")
    return n


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def report(paths):
    recs = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            recs += [json.loads(line) for line in fh if line.strip()]
    by = defaultdict(list)
    for r in recs:
        by[r["variant"]].append(r)
    lines = ["variant         visits  clean  refused  error  clean%   search-refused  detail-refused  page-refused"]
    rows = []
    for v, rs in by.items():
        clean = sum(r["result"] == "clean" for r in rs)
        refused = sum(r["result"] == "refused" for r in rs)
        err = sum(r["result"] == "error" for r in rs)
        kinds = defaultdict(lambda: [0, 0])
        for r in rs:
            for q in r["requests"]:
                kinds[q["kind"]][1] += 1
                kinds[q["kind"]][0] += q["outcome"] in ("refused", "blocked")
        pct = 100.0 * clean / len(rs) if rs else 0.0
        rows.append((pct, v, len(rs), clean, refused, err, kinds))
    for pct, v, n, clean, refused, err, kinds in sorted(rows, reverse=True):
        def k(name):
            a, b = kinds.get(name, [0, 0])
            return f"{a}/{b}" if b else "-"
        lines.append(f"{v:15s} {n:6d} {clean:6d} {refused:8d} {err:6d} {pct:6.1f}%   "
                     f"{k('search'):>14s}  {k('detail'):>14s}  {k('page'):>12s}")
    statuses = defaultdict(int)
    servers = defaultdict(int)
    for r in recs:
        for q in r["requests"]:
            statuses[(q["outcome"], q["status"])] += 1
            if q["outcome"] in ("refused", "blocked"):
                servers[q.get("server") or "?"] += 1
    lines.append("answers: " + ", ".join(f"{o} {s}: {c}" for (o, s), c in sorted(statuses.items())))
    if servers:
        lines.append("refusals by server header: " + ", ".join(f"{s}: {c}" for s, c in servers.items()))
    zones = defaultdict(lambda: [0, 0])
    for r in recs:
        z = r["host"].split(".")[1] if r["host"].count(".") >= 3 else r["host"].split(".")[0]
        zones[z][1] += 1
        zones[z][0] += r["result"] == "clean"
    lines.append("clean by data center: " + ", ".join(
        f"{z} {a}/{b}" for z, (a, b) in sorted(zones.items(), key=lambda x: -x[1][1])))
    notes = defaultdict(int)
    for r in recs:
        for q in r["requests"]:
            if q["outcome"] != "ok" and q.get("note"):
                notes[q["note"][:80]] += 1
    for note, c in sorted(notes.items(), key=lambda x: -x[1])[:5]:
        lines.append(f"  {c}x {note}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("boards", help="list Workday boards from the scraper modules (JSON)")
    b.add_argument("--scrapers-dir", required=True)
    b.add_argument("--sample", type=int, default=30)
    b.add_argument("--seed", type=int, default=1)
    r = sub.add_parser("run", help="run the variants against the boards")
    r.add_argument("--boards", required=True)
    r.add_argument("--variants", default=",".join(ALL_VARIANTS))
    r.add_argument("--rounds", type=int, default=1)
    r.add_argument("--details", type=int, default=2, help="job pages per visit")
    r.add_argument("--gap", type=float, default=20.0, help="seconds between any two requests")
    r.add_argument("--rest", type=float, default=300.0, help="seconds to rest after a refusal")
    r.add_argument("--hours", type=float, default=0, help="stop after this many hours (0 = no limit)")
    r.add_argument("--seed", type=int, default=7)
    r.add_argument("--out", required=True)
    r.add_argument("--rewrite", help=argparse.SUPPRESS)  # tests: send to a local server
    p = sub.add_parser("report", help="summarize results")
    p.add_argument("files", nargs="+")
    args = ap.parse_args(argv)

    if args.cmd == "boards":
        boards = find_boards(args.scrapers_dir)
        picked = sample_boards(boards, args.sample, args.seed)
        print(json.dumps(picked, indent=1))
        print(f"{len(boards)} boards found, {len(picked)} picked", file=sys.stderr)
        return 0
    if args.cmd == "run":
        boards = json.loads(Path(args.boards).read_text())
        variants, missing = available_variants([v.strip() for v in args.variants.split(",") if v.strip()])
        if missing:
            print("skipped (not available here): " + ", ".join(missing), file=sys.stderr)
        if not variants:
            print("no variant can run", file=sys.stderr)
            return 2
        stop_at = time.time() + args.hours * 3600 if args.hours else None
        print(f"{len(boards)} boards x {len(variants)} variants x {args.rounds} rounds, "
              f"gap {args.gap}s, rest {args.rest}s: {', '.join(variants)}", flush=True)
        n = run(boards, variants, args.rounds, args.details, args.gap, args.rest, args.out,
                args.seed, rewrite=args.rewrite, stop_at=stop_at,
                log=lambda s: print(s, flush=True))
        print(f"done: {n} visits written to {args.out}")
        return 0
    print(report(args.files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
