"""Why do changedetection's Workday watches get HTTP 429? Find out, one request at a time.

Runs on the Oracle server with the tracker's venv python. Reads the API key
from ~/.job_tracker/changedetection.env (never printed).

    python scripts/changedetection_diagnose.py report
        Read-only. Errors and healthy watches by Workday cluster (wd1, wd3, ...)
        and by when they were last checked, plus how one failing and one healthy
        watch are set up (method, headers, body, fetcher, interval).

    python scripts/changedetection_diagnose.py probe --count 3 --gap 30 [--ua "..."]
        Sends each of 3 failing boards' own search request three ways, one
        request every --gap seconds: (a) curl with browser headers, (b) python
        requests with the same headers, (c) python requests the way
        changedetection sends it (its user agent and the watch's headers).
        Prints the status and whether Workday answered with jobs or a block page.

    python scripts/changedetection_diagnose.py recheck --count 3 --gap 120
        Asks changedetection to recheck 3 failing watches, one at a time with
        --gap seconds between them, and prints each new result.

    python scripts/changedetection_diagnose.py recheck --all --gap 45
        The slow recheck of every failing watch.

    python scripts/changedetection_diagnose.py set-headers --dry-run
    python scripts/changedetection_diagnose.py set-headers
    python scripts/changedetection_diagnose.py set-headers --restore /tmp/cddiag/headers_backup.json
        THE FIX: give every Workday watch the browser-style headers that got
        jobs in the probe (current Chrome user agent, JSON Accept and
        Content-Type, Origin, Referer). Other headers a watch has are kept.
        Old headers are saved first; --restore puts them back.
        Only set-headers changes anything; it deletes nothing.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import requests  # noqa: E402

from app.changedetection_feed import load_settings, parse_cxs_url  # noqa: E402

# changedetection 0.71.5's default user agent for its plain-requests fetcher
CD_DEFAULT_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/87.0.4280.66 Safari/537.36")
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
DEFAULT_BODY = '{"appliedFacets":{},"limit":20,"offset":0,"searchText":""}'
SECRET_HEADER = re.compile(r"auth|cookie|token|key|secret", re.I)
CLUSTER_RE = re.compile(r"\.(wd\d+)\.", re.I)


def cluster_of(url):
    match = CLUSTER_RE.search(url or "")
    return match.group(1).lower() if match else "other"


def board_page(url):
    parts = parse_cxs_url(url) or {}
    return f"https://{parts.get('host', '')}/en-US/{parts.get('site', '')}"


def browser_headers(url):
    """Headers that look like the board's own page asking for jobs."""
    page = board_page(url)
    return {"Accept": "application/json", "Content-Type": "application/json",
            "Accept-Language": "en-US", "User-Agent": BROWSER_UA,
            "Origin": page.split("/en-US")[0], "Referer": page}


def merged_headers(existing, url):
    """The watch's headers with the browser ones set (case-insensitive keys)."""
    wanted = browser_headers(url)
    lowered = {k.lower() for k in wanted}
    kept = {k: v for k, v in (existing or {}).items() if k.lower() not in lowered}
    return {**kept, **wanted}


def classify_reply(status, body):
    text = (body or "")[:4000]
    if status == 200 and '"jobPostings"' in text:
        return "jobs"
    if re.search(r"security check|access denied|captcha|support id", text, re.I):
        return "block page"
    if status == 429:
        return "429"
    return "other"


class Api:
    def __init__(self):
        url, key = load_settings()
        if not key:
            sys.exit("CHANGEDETECTION_API_KEY is not set (~/.job_tracker/changedetection.env)")
        self.base = url
        self.headers = {"x-api-key": key}

    def get(self, path, **params):
        r = requests.get(f"{self.base}/api/v1/{path}", headers=self.headers, params=params, timeout=30)
        r.raise_for_status()
        return r

    def watches(self):
        return {u: w for u, w in self.get("watch").json().items() if parse_cxs_url(w.get("url", ""))}

    def watch(self, uuid):
        return self.get(f"watch/{uuid}").json()


def _when(epoch):
    try:
        return datetime.fromtimestamp(float(epoch), tz=timezone.utc).strftime("%m-%d %H:00 UTC")
    except (TypeError, ValueError):
        return "never"


def _setup(watch):
    headers = {k: ("<hidden>" if SECRET_HEADER.search(k) else v)
               for k, v in (watch.get("headers") or {}).items()}
    return {
        "method": watch.get("method"),
        "fetch_backend": watch.get("fetch_backend"),
        "headers": headers,
        "body": watch.get("body"),
        "time_between_check": {k: v for k, v in (watch.get("time_between_check") or {}).items() if v},
        "proxy": watch.get("proxy"),
        "processor": watch.get("processor"),
    }


def cmd_report(api, args):
    watches = api.watches()
    failing = {u: w for u, w in watches.items() if w.get("last_error") and not w.get("paused")}
    healthy = {u: w for u, w in watches.items() if not w.get("last_error") and not w.get("paused")}
    paused = len(watches) - len(failing) - len(healthy)
    print(f"Workday watches {len(watches)}: failing {len(failing)}, healthy {len(healthy)}, paused {paused}")

    messages = Counter(re.sub(r"\s+", " ", str(w["last_error"]))[:90] for w in failing.values())
    print("\nError messages:")
    for text, n in messages.most_common(5):
        print(f"  {n:4d}  {text}")

    by_cluster = defaultdict(lambda: [0, 0])
    for w in failing.values():
        by_cluster[cluster_of(w["url"])][0] += 1
    for w in healthy.values():
        by_cluster[cluster_of(w["url"])][1] += 1
    print("\nBy Workday cluster (failing / healthy):")
    for name, (bad, good) in sorted(by_cluster.items(), key=lambda kv: -sum(kv[1])):
        print(f"  {name:6s} {bad:4d} / {good:4d}")

    print("\nFailing watches by hour last checked:")
    for hour, n in sorted(Counter(_when(w.get("last_checked")) for w in failing.values()).items()):
        print(f"  {hour}  {n}")
    print("Healthy watches by hour last checked:")
    for hour, n in sorted(Counter(_when(w.get("last_checked")) for w in healthy.values()).items()):
        print(f"  {hour}  {n}")

    for label, group in (("failing", failing), ("healthy", healthy)):
        if group:
            uuid = sorted(group, key=lambda u: group[u].get("title") or "")[0]
            print(f"\nOne {label} watch ({group[uuid].get('title')}, {cluster_of(group[uuid]['url'])}):")
            print("  " + json.dumps(_setup(api.watch(uuid)), indent=2).replace("\n", "\n  "))


def _curl(url, body, headers):
    cmd = ["curl", "-sS", "-m", "30", "-o", "-", "-w", "\n__STATUS__%{http_code}", "-X", "POST", url,
           "--data-binary", body]
    for k, v in headers.items():
        cmd += ["-H", f"{k}: {v}"]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    text, _, status = out.rpartition("\n__STATUS__")
    return int(status or 0), text


_LAST_HEADERS = {}


def _py(url, body, headers):
    _LAST_HEADERS.clear()
    try:
        r = requests.post(url, data=body.encode(), headers=headers, timeout=30)
        _LAST_HEADERS.update({k: r.headers.get(k) for k in ("Retry-After", "Server")
                              if r.headers.get(k)})
        return r.status_code, r.text
    except requests.RequestException as exc:
        return 0, str(exc)


def _pick_failing(api, args):
    watches = api.watches()
    names = set(args.titles.split(",")) if args.titles else None
    picked = [(u, w) for u, w in sorted(watches.items(), key=lambda kv: kv[1].get("title") or "")
              if (names is not None and w.get("title") in names)
              or (names is None and w.get("last_error") and not w.get("paused"))]
    if not names:
        # one per cluster first, so a cluster-wide limit shows up
        seen, spread = set(), []
        for u, w in picked:
            c = cluster_of(w["url"])
            if c not in seen:
                seen.add(c)
                spread.append((u, w))
        picked = spread + [p for p in picked if p not in spread]
    return picked if args.all else picked[:args.count]


def cmd_probe(api, args):
    first = True
    for uuid, summary in _pick_failing(api, args):
        watch = api.watch(uuid)
        url, body = watch["url"], watch.get("body") or DEFAULT_BODY
        browser = browser_headers(url)
        cd_headers = {"User-Agent": args.ua or CD_DEFAULT_UA, **(watch.get("headers") or {})}
        print(f"\n{summary.get('title')} ({cluster_of(url)})  {url}")
        ways = (("a curl + browser headers", _curl, browser),
                ("b python + browser headers", _py, browser),
                ("c python like changedetection", _py, cd_headers))
        if args.browser_only:
            ways = ways[1:2]
        for label, send, headers in ways:
            if not first:
                time.sleep(args.gap)
            first = False
            status, text = send(url, body, headers)
            extra = f"  {dict(_LAST_HEADERS)}" if send is _py and status != 200 and _LAST_HEADERS else ""
            print(f"  {label:32s} HTTP {status:3d}  {classify_reply(status, text)}{extra}")


def cmd_recheck(api, args):
    picked = _pick_failing(api, args)
    print(f"Rechecking {len(picked)} failing watches, {args.gap}s apart")
    counts = Counter()
    for i, (uuid, summary) in enumerate(picked):
        if i:
            time.sleep(args.gap)
        before = summary.get("last_checked")
        api.get(f"watch/{uuid}", recheck="1")
        result = "no result after 120s"
        for _ in range(24):
            time.sleep(5)
            w = api.watch(uuid)
            if w.get("last_checked") != before:
                result = "ok" if not w.get("last_error") else re.sub(r"\s+", " ", str(w["last_error"]))[:80]
                break
        counts["ok" if result == "ok" else "error"] += 1
        print(f"  {summary.get('title'):24s} {cluster_of(summary['url']):5s} {result}")
    print(f"Done: {counts['ok']} ok, {counts['error']} still failing")


def _put_headers(api, uuid, headers):
    r = requests.put(f"{api.base}/api/v1/watch/{uuid}", headers=api.headers,
                     json={"headers": headers}, timeout=30)
    if r.status_code != 200:
        sys.exit(f"update of {uuid} refused, HTTP {r.status_code} {r.text[:120]}")
    time.sleep(0.2)


def cmd_set_headers(api, args):
    if args.restore:
        saved = json.load(open(args.restore))
        for uuid, headers in saved.items():
            _put_headers(api, uuid, headers)
        print(f"restored the headers of {len(saved)} watches from {args.restore}")
        return
    watches = api.watches()
    changed = 0
    backup = {}
    for i, uuid in enumerate(sorted(watches, key=lambda u: watches[u].get("title") or "")):
        current = api.watch(uuid).get("headers") or {}
        new = merged_headers(current, watches[uuid]["url"])
        if new == current:
            continue
        changed += 1
        if args.dry_run:
            if changed == 1:
                print(f"Example, {watches[uuid].get('title')}:")
                print("  " + json.dumps({k: ("<hidden>" if SECRET_HEADER.search(k) else v)
                                          for k, v in new.items()}, indent=2).replace("\n", "\n  "))
            continue
        backup[uuid] = current
        with open(args.backup, "w") as fh:  # written before each change, so a stop loses nothing
            json.dump(backup, fh)
        _put_headers(api, uuid, new)
    verb = "would update" if args.dry_run else "updated"
    print(f"{verb} {changed} of {len(watches)} Workday watches"
          + ("" if args.dry_run or not changed else f"; old headers saved in {args.backup}"))
    if not args.dry_run and watches:
        uuid = next(iter(watches))
        ua = (api.watch(uuid).get("headers") or {}).get("User-Agent", "")
        print("check:", "browser user agent set" if "Chrome/131" in ua else "NOT SET")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("report")
    for name in ("probe", "recheck"):
        p = sub.add_parser(name)
        p.add_argument("--count", type=int, default=3)
        p.add_argument("--all", action="store_true")
        p.add_argument("--gap", type=int, default=30 if name == "probe" else 120)
        p.add_argument("--titles", help="comma-separated watch titles instead of picking")
        if name == "probe":
            p.add_argument("--ua", help="changedetection's user agent if it isn't the default")
            p.add_argument("--browser-only", action="store_true",
                           help="one request per board: python with browser headers")
    fix = sub.add_parser("set-headers")
    fix.add_argument("--dry-run", action="store_true")
    fix.add_argument("--backup", default="/tmp/cddiag/headers_backup.json",
                     help="where the old headers are saved before changing them")
    fix.add_argument("--restore", help="put back the headers saved in this backup file")
    args = parser.parse_args(argv)
    api = Api()
    {"report": cmd_report, "probe": cmd_probe, "recheck": cmd_recheck,
     "set-headers": cmd_set_headers}[args.cmd](api, args)


if __name__ == "__main__":
    main()
