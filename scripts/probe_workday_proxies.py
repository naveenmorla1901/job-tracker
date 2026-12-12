"""Measure how quickly the Workday proxy pool recovers from a 429.

Run on the deployed host (the proxy pool lives in
``~/.job_tracker/workday_proxy.env``)::

    python scripts/probe_workday_proxies.py

It sends one small Workday search request per proxy at t=0 and retries the
proxies that were throttled after 30, 60, 120, and 300 seconds. This is a
read-only diagnostic used to choose a safe ``WORKDAY_PROXY_COOLDOWN_SECONDS``
and ``WORKDAY_REQUESTS_PER_SECOND`` for a small pool.
"""

import os
import re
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
CHECKPOINTS = (0, 30, 60, 120, 300)


def proxies_from_env():
    """The same merged, de-duplicated pool the scrapers build at import time."""
    value = "\n".join(
        filter(
            None,
            (
                os.getenv("WORKDAY_PROXY_URLS"),
                os.getenv("WORKDAY_PROXY_URL"),
            ),
        )
    )
    seen = set()
    proxies = []
    for chunk in value.replace(",", "\n").splitlines():
        chunk = chunk.strip()
        if chunk and chunk not in seen:
            seen.add(chunk)
            proxies.append(chunk)
    return proxies


def probe(proxy):
    try:
        response = requests.post(
            TEST_URL,
            json=PAYLOAD,
            headers=HEADERS,
            proxies={"http": proxy, "https": proxy} if proxy else {},
            timeout=15,
        )
        return str(response.status_code)
    except Exception as exc:  # noqa: BLE001 - diagnostic prints the failure kind
        return failure_kind(exc)


def failure_kind(exc):
    """Exception type plus the proxy's tunnel status, never the proxy URL.

    ``ProxyError(407)`` means that proxy's credentials are rejected (the
    adapter parks it); any other ProxyError is a dead or refusing tunnel.
    """
    kind = type(exc).__name__
    match = re.search(r"Tunnel connection failed: (\d{3})", str(exc))
    if match:
        return "{}({})".format(kind, match.group(1))
    if "Proxy Authentication Required" in str(exc):
        return "{}(407)".format(kind)
    return kind


def main():
    proxies = proxies_from_env()
    if not proxies:
        print("No WORKDAY_PROXY_URLS/WORKDAY_PROXY_URL in the environment")
        return

    # The datacenter IP is the one the pool was added to avoid. Probe it first:
    # if Workday still answers directly, it is a free extra lane.
    print("direct: {}".format(probe(None)), flush=True)

    print("probing {} proxy(ies)".format(len(proxies)), flush=True)
    pending = list(enumerate(proxies, 1))
    started = time.monotonic()
    for checkpoint in CHECKPOINTS:
        delay = checkpoint - (time.monotonic() - started)
        if delay > 0:
            time.sleep(delay)
        if not pending:
            break
        for index, proxy in list(pending):
            result = probe(proxy)
            print("t={}s proxy{}: {}".format(checkpoint, index, result), flush=True)
            if result == "200":
                pending.remove((index, proxy))
    if pending:
        print("still throttled after {}s: {}".format(CHECKPOINTS[-1], len(pending)), flush=True)
    else:
        print("all proxies answered within {}s".format(CHECKPOINTS[-1]), flush=True)


if __name__ == "__main__":
    main()
