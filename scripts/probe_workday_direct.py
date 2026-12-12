"""Measure how much direct (non-proxy) Workday traffic the host can sustain.

Run on the deployed host::

    python scripts/probe_workday_direct.py

The datacenter IP is the one the proxy pool was added to avoid, but Workday's
per-IP bucket may have recovered. This sends one small search every 5 seconds
and prints the status, so a run of 200s proves direct egress is a usable extra
lane and a quick 429 proves it is not.
"""

import argparse
import time

import requests

TEST_URL = "https://abbott.wd5.myworkdayjobs.com/wday/cxs/abbott/abbottcareers/jobs"
HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://abbott.wd5.myworkdayjobs.com/abbottcareers",
}
PAYLOAD = {"appliedFacets": {}, "searchText": "Data Scientist", "limit": 1, "offset": 0}
INTERVAL = 5.0
REQUESTS = 12


def main(argv=None):
    # Parse args so --help prints usage instead of firing live requests.
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args(argv)
    ok = 0
    for index in range(1, REQUESTS + 1):
        started = time.monotonic()
        try:
            response = requests.post(
                TEST_URL, json=PAYLOAD, headers=HEADERS, proxies={}, timeout=15
            )
            result = str(response.status_code)
        except Exception as exc:  # noqa: BLE001 - diagnostic prints the failure kind
            result = type(exc).__name__
        elapsed = time.monotonic() - started
        ok += result == "200"
        print(
            "request {}: {} ({:.1f}s)".format(index, result, elapsed), flush=True
        )
        time.sleep(max(0.0, INTERVAL - elapsed))
    print("direct successes: {}/{}".format(ok, REQUESTS), flush=True)


if __name__ == "__main__":
    main()
