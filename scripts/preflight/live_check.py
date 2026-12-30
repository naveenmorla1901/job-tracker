#!/usr/bin/env python3
"""Read-only live check of preflight.py (Python 3.8+, standard library only, writes nothing).
Reads lines "<id> <GO|SKIP> <url>" from stdin, fetches each posting once with a 3 s gap,
prints "<id> <verdict> want=<x> http=<code> chars=<n> <reason>" and a SUMMARY line.
Usage: nice -n 19 python3 -I live_check.py < list.txt"""
import os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preflight import fetch_text, judge

def main():
    rows = [l.split(None, 2) for l in sys.stdin.read().splitlines() if l.strip() and not l.startswith("#")]
    today, right, t0 = dt.date.today(), 0, time.time()
    for pid, want, url in rows:
        status, text = fetch_text(url.strip())
        verdict, why = judge({"url": url, "notes": "Role · Company"}, text, status, set(), {}, today)
        right += verdict == want
        print("%s %s want=%s http=%s chars=%d %s" % (pid, verdict, want, status, len(text or ""), why[:70]))
        sys.stdout.flush()
        time.sleep(3)
    print("SUMMARY right=%d/%d seconds=%d" % (right, len(rows), time.time() - t0))

if __name__ == "__main__":
    main()
