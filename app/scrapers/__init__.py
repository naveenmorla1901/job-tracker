# Scrapers package initialization
import importlib
import os
import inspect
import logging
import re
import sys
import time
import zlib
from functools import lru_cache, wraps
from pathlib import Path

# Get environment
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
is_test = ENVIRONMENT == "test"

logger = logging.getLogger("app.scrapers")


# --- Workday request budget -------------------------------------------------
# Workday serves every tenant from shared hosts (wd1, wd5, ...) and rate-limits by
# client IP across all of them, so a parallel cycle must budget Workday traffic as
# a whole. Inside a scheduled scraper run (begin_scraper_run) the adapter below:
#   * fetches each Workday job page once: the same job comes back for several of
#     the role searches and every scraper re-downloads it just to read datePosted;
#   * skips pages the search results already show as older than the run's window
#     ("Posted 30+ Days Ago"), answering with a stand-in page whose JSON-LD
#     datePosted carries that age, so the scraper drops the job exactly as it would
#     with the real page (all Workday scrapers read datePosted from JSON-LD);
#   * holds one of a few cross-process slots per Workday request (set_workday_slots);
#   * paces the whole pool to a shared requests-per-second budget
#     (set_workday_budget), because the per-IP limit is about burst rate, not
#     just concurrency: two in-flight requests still hammer Workday fast enough
#     to trip 429s for every tenant.
_WORKDAY_HOSTS = ("myworkdayjobs.com", "myworkdaysite.com")
_POSTED_RE = None
_run_state = {"active": False, "days": None, "pages": {}, "posted": {}, "known": {}, "skipped": 0}
_workday_slots = None
_workday_rate = 0.0
_workday_next = None
_workday_lock = None
# A host that answers 429 is already over its limit; retrying every role for
# the rest of the scraper just keeps the block alive. Skip that host for a
# cooldown so one throttled board cannot stall the whole cycle.
_WORKDAY_429_COOLDOWN = float(os.getenv("WORKDAY_429_COOLDOWN_SECONDS", "900"))
# Scrapers often call requests.get/post without a timeout, so a dead proxy
# tunnel or a stalled career site can hold a worker for minutes. Apply a sane
# (connect, read) default at the adapter when the caller did not pass one.
_HTTP_DEFAULT_TIMEOUT = (
    float(os.getenv("SCRAPER_HTTP_CONNECT_TIMEOUT_SECONDS", "5")),
    float(os.getenv("SCRAPER_HTTP_TIMEOUT_SECONDS", "20")),
)
_workday_blocked_until = {}
# Workday's edge blocks requests that don't look like its own job page asking
# for results. A Dec 2026 test from the Oracle server: browser-style requests
# (current Chrome user agent, JSON Accept, Origin and Referer of the board)
# got jobs 5 times out of 6, while an old user agent with no Origin was
# refused every time. Each scraper sets its own headers (many still a 2021
# Chrome 91 agent), so the adapter sets these on every Workday request.
WORKDAY_USER_AGENT = os.getenv(
    "WORKDAY_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
)
# Without a proxy pool every Workday request leaves from one address (the
# server's own, or a single proxy). Space those
# out one at a time across all workers (in addition to
# WORKDAY_REQUESTS_PER_SECOND) so the boards see a slow, steady visitor
# instead of a burst. 0 turns this off.
_WORKDAY_DIRECT_GAP = max(0.0, float(os.getenv("WORKDAY_DIRECT_GAP_SECONDS", "5")))


def _workday_board_root(url):
    """https://host/<site> for a CXS or job URL, the page a browser would be on."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    site = None
    if len(parts) >= 4 and parts[0] == "wday" and parts[1] == "cxs":
        site = parts[3]
    elif parts:
        site = parts[1] if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]) and len(parts) > 1 else parts[0]
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return origin, (f"{origin}/en-US/{site}" if site and site != "job" else f"{origin}/")


def browser_headers_for_workday(request):
    """Make a Workday request look like the board's own page (in place)."""
    origin, page = _workday_board_root(request.url)
    headers = request.headers
    headers["User-Agent"] = WORKDAY_USER_AGENT
    headers.setdefault("Accept-Language", "en-US,en;q=0.9")
    if "/wday/cxs/" in request.url:
        headers["Accept"] = "application/json"
        if request.method == "POST":
            headers.setdefault("Content-Type", "application/json")
            headers["Origin"] = origin
    if not headers.get("Referer") or not str(headers.get("Referer")).startswith(origin):
        headers["Referer"] = page
    return request
# Workday throttles datacenter egress ranges and limits each client IP
# separately. With a pool of proxies, Workday requests rotate across them
# round-robin so one IP's budget does not gate the whole cycle; every other
# host stays direct.
def _parse_workday_proxies(value):
    """Split a comma/newline separated proxy list, keeping order, dropping repeats.

    A repeated entry would share one slot in the cross-worker cooldown arrays
    and get twice the traffic, so each proxy appears once.
    """
    proxies = []
    for chunk in (value or "").replace(",", "\n").splitlines():
        chunk = chunk.strip()
        if chunk and chunk not in proxies:
            proxies.append(chunk)
    return proxies


# Deploy merges both secrets into WORKDAY_PROXY_URLS; merge here too so a host
# that still sets both gets the same pool scripts/probe_workday_proxies.py sees.
_WORKDAY_PROXIES = _parse_workday_proxies(
    "\n".join(
        filter(None, (os.getenv("WORKDAY_PROXY_URLS"), os.getenv("WORKDAY_PROXY_URL")))
    )
)
# Proxies recover from a 429 at very different speeds: the production probe
# (scripts/probe_workday_proxies.py) saw one answer again after 30s while
# others were still throttled after 5 minutes. Parking every proxy for the same
# long cooldown wasted the fast ones, so the first 429 parks a proxy briefly and
# repeat 429s back it off: 60s, 120s, 240s, then 300s for the rest of the cycle.
_WORKDAY_PROXY_COOLDOWN = float(
    os.getenv("WORKDAY_PROXY_COOLDOWN_SECONDS", "60")
)
_WORKDAY_PROXY_COOLDOWN_MAX = float(
    os.getenv("WORKDAY_PROXY_COOLDOWN_MAX_SECONDS", "300")
)
# A tunnel that cannot connect is usually dead for the rest of the cycle; back
# it off from 5 minutes to an hour so it is not retried every few boards.
_WORKDAY_PROXY_FAILURE_COOLDOWN = float(
    os.getenv("WORKDAY_PROXY_FAILURE_COOLDOWN_SECONDS", "300")
)
_WORKDAY_PROXY_FAILURE_COOLDOWN_MAX = float(
    os.getenv("WORKDAY_PROXY_FAILURE_COOLDOWN_MAX_SECONDS", "3600")
)
# A 429 means "this IP is over budget for this board", so retry the same request
# on the next proxy instead of dropping that role search. Three different
# proxies failing means the board itself is throttled, so stop there.
_WORKDAY_PROXY_ATTEMPTS = max(
    1, int(os.getenv("WORKDAY_PROXY_ATTEMPTS", "3"))
)
# When every proxy is cooling, a request waits this long in total for one to
# come back before it is reported as skipped. Direct egress is what Workday is
# throttling, so a direct retry only wastes a request and never succeeds.
_WORKDAY_PROXY_CONNECT_TIMEOUT = float(
    os.getenv("WORKDAY_PROXY_CONNECT_TIMEOUT_SECONDS", "8")
)
_WORKDAY_PROXY_MAX_WAIT = float(
    os.getenv("WORKDAY_PROXY_MAX_WAIT_SECONDS", "300")
)
# Waiting on a board that itself refused the proxies is worth less: it holds a
# worker for a site that is likely to refuse again.
_WORKDAY_HOST_MAX_WAIT = float(
    os.getenv("WORKDAY_HOST_MAX_WAIT_SECONDS", "90")
)
# A 429 parks a proxy only for the board that sent it, so one throttled board
# cannot empty the pool for all the others. If this many different boards refuse
# the same proxy with no success in between, the IP itself is throttled and the
# proxy is parked for every board.
_WORKDAY_PROXY_HOST_LIMIT = max(
    1, int(os.getenv("WORKDAY_PROXY_HOST_LIMIT", "3"))
)
# Some Workday data centers throttle an IP for every board they host, not per
# board: in the 2026-12-14 cycle every wd3 (EU) board failed or came back partial
# while the same proxies worked on wd1/wd5. For these zones a 429 parks the proxy
# for every board in the zone (shared by all workers), so the other boards there
# stop spending requests on an IP the data center has already refused.
_WORKDAY_SHARED_ZONES = tuple(
    zone.strip().lower()
    for zone in os.getenv("WORKDAY_SHARED_THROTTLE_ZONES", "wd3").split(",")
    if zone.strip()
)
# Status of a request that was never sent because no proxy was free. It must not
# be 429 (the site said nothing) or 5xx (scrapers read that as a site outage).
WORKDAY_SKIPPED_STATUS = 499
_workday_proxy_blocked_until = {}
_workday_proxy_strikes = {}
_workday_proxy_failures = {}
# Per (proxy, host): local to the worker, because one worker scrapes one board.
_workday_host_blocked_until = {}
_workday_host_strikes = {}
# Boards that refused every attempt of a request get one attempt until they
# answer again.
_workday_throttled_hosts = set()
# Per proxy: hashes of the boards that refused it since its last success.
_workday_proxy_refusers = {}
_workday_shared_proxy_hosts = None
# Per (proxy, zone) deadline for the zones above; the shared array is laid out
# zone-major, proxy-minor.
_workday_zone_blocked_until = {}
_workday_shared_zone_until = None
# The scheduler shares these with every worker so a proxy one worker finds
# throttled is skipped by all of them; otherwise each worker burns a request
# rediscovering the same 429.
_workday_shared_proxy_until = None
_workday_shared_proxy_counts = None
# A 407 means that proxy's credentials are rejected. The pool merges entries
# from more than one secret, so one stale entry must not switch the healthy
# ones off: a 407 parks just that proxy for the failure-max cooldown (shared
# with every worker). Only when every proxy has answered 407 is the pool
# switched off for the process, falling back to direct egress. Direct egress
# from the datacenter IP is throttled almost completely, so disabling the pool
# on the first 407 failed ~200 Workday boards in a cycle.
_workday_proxy_disabled = False
_workday_proxy_auth_failed = set()
# Spawn workers start at different points so six first requests do not all
# land on the same proxy.
_workday_proxy_index = (
    os.getpid() % len(_WORKDAY_PROXIES) if len(_WORKDAY_PROXIES) > 1 else 0
)


def set_workday_proxy(value):
    """Set the Workday proxy pool (single URL or comma/newline list)."""
    global _WORKDAY_PROXIES, _workday_proxy_index, _workday_proxy_disabled
    _WORKDAY_PROXIES = _parse_workday_proxies(value)
    _workday_proxy_index = 0
    _workday_proxy_blocked_until.clear()
    _workday_proxy_strikes.clear()
    _workday_proxy_failures.clear()
    _workday_proxy_auth_failed.clear()
    _workday_host_blocked_until.clear()
    _workday_host_strikes.clear()
    _workday_throttled_hosts.clear()
    _workday_proxy_refusers.clear()
    _workday_zone_blocked_until.clear()
    _workday_proxy_disabled = False


def workday_proxy_count():
    """How many Workday egress proxies are configured (0 means direct)."""
    return len(_WORKDAY_PROXIES)


_SCRAPERS_DIR = Path(__file__).resolve().parent
_ALIAS_IMPORT_RE = re.compile(r"from\s+app\.scrapers\.([a-z0-9_]+)\s+import")


def _source_targets_workday(scraper_name, seen):
    """Walk a scraper's source (and one level of aliases) for a Workday host."""
    if scraper_name in seen:
        return False
    seen.add(scraper_name)
    try:
        source = (_SCRAPERS_DIR / f"{scraper_name}.py").read_text(
            encoding="utf-8", errors="ignore"
        )
    except OSError:
        return False
    if any(host in source for host in _WORKDAY_HOSTS):
        return True
    return any(
        _source_targets_workday(alias, seen)
        for alias in _ALIAS_IMPORT_RE.findall(source)
    )


@lru_cache(maxsize=None)
def is_workday_scraper(scraper_name):
    """True when a scraper module targets a Workday-hosted job board.

    Reads the module source instead of importing it: the scheduler parent
    process plans a whole cycle and should not import hundreds of scrapers just
    to pick a role list. Alias modules (``hartfordfinancial`` -> ``hartford``)
    are followed so they inherit their target's answer.
    """
    return _source_targets_workday(scraper_name, set())


def _workday_proxy_slot(proxy):
    """Position of ``proxy`` in the configured pool, or None."""
    try:
        return _WORKDAY_PROXIES.index(proxy)
    except ValueError:
        return None


def _shared_count(offset, slot):
    """Read one shared proxy counter (offset 0 = 429s, 1 = tunnel failures)."""
    if slot is None or _workday_shared_proxy_counts is None:
        return 0
    try:
        return int(_workday_shared_proxy_counts[offset * len(_WORKDAY_PROXIES) + slot])
    except (IndexError, TypeError):
        return 0


def _set_shared_count(offset, slot, value):
    if slot is None or _workday_shared_proxy_counts is None:
        return
    try:
        _workday_shared_proxy_counts[offset * len(_WORKDAY_PROXIES) + slot] = value
    except (IndexError, TypeError):
        pass


def _shared_blocked_until(slot):
    if slot is None or _workday_shared_proxy_until is None:
        return 0.0
    try:
        return _workday_shared_proxy_until[slot]
    except (IndexError, TypeError):
        return 0.0


def _workday_proxy_blocked_for(proxy):
    """Latest cooldown for a proxy, including what other workers have seen."""
    return max(
        _workday_proxy_blocked_until.get(proxy, 0.0),
        _shared_blocked_until(_workday_proxy_slot(proxy)),
    )


def _workday_zone(host):
    """The shared-throttle zone a Workday host belongs to (e.g. "wd3"), or None."""
    for label in (host or "").lower().split(".")[:-2]:
        if label in _WORKDAY_SHARED_ZONES:
            return label
    return None


def _zone_index(proxy, zone):
    slot = _workday_proxy_slot(proxy)
    if slot is None or zone not in _WORKDAY_SHARED_ZONES:
        return None
    return _WORKDAY_SHARED_ZONES.index(zone) * len(_WORKDAY_PROXIES) + slot


def _workday_zone_blocked_for(proxy, zone):
    until = _workday_zone_blocked_until.get((proxy, zone), 0.0)
    index = _zone_index(proxy, zone)
    if index is not None and _workday_shared_zone_until is not None:
        try:
            until = max(until, _workday_shared_zone_until[index])
        except (IndexError, TypeError):
            pass
    return until


def _set_workday_zone_blocked(proxy, zone, until):
    _workday_zone_blocked_until[(proxy, zone)] = until
    index = _zone_index(proxy, zone)
    if index is not None and _workday_shared_zone_until is not None:
        try:
            _workday_shared_zone_until[index] = until
        except (IndexError, TypeError):
            pass


def workday_zone_slots():
    """Size of the shared array of per-zone proxy deadlines."""
    return len(_WORKDAY_PROXIES) * len(_WORKDAY_SHARED_ZONES)


def _workday_proxy_free_at(proxy, host=None):
    """When a proxy may next be used, for ``host`` if one is given."""
    until = _workday_proxy_blocked_for(proxy)
    if host:
        until = max(until, _workday_host_blocked_until.get((proxy, host), 0.0))
        zone = _workday_zone(host)
        if zone:
            until = max(until, _workday_zone_blocked_for(proxy, zone))
    return until


def _workday_proxy_is_blocked(proxy, host=None):
    return _workday_proxy_free_at(proxy, host) > time.monotonic()


def _next_workday_proxy(host=None):
    """Round-robin to the next proxy that is not cooling down."""
    global _workday_proxy_index
    total = len(_WORKDAY_PROXIES)
    if not total:
        return None
    for _ in range(total):
        proxy = _WORKDAY_PROXIES[_workday_proxy_index % total]
        _workday_proxy_index += 1
        if not _workday_proxy_is_blocked(proxy, host):
            return proxy
    return None


def _workday_proxy_wait_seconds(host=None):
    """Seconds until the first cooling proxy returns; 0 when none is cooling."""
    now = time.monotonic()
    waits = []
    for proxy in _WORKDAY_PROXIES:
        until = _workday_proxy_free_at(proxy, host)
        if until > now:
            waits.append(until - now)
    return min(waits) if waits else 0.0


def _block_workday_proxy(proxy, until):
    _workday_proxy_blocked_until[proxy] = until
    slot = _workday_proxy_slot(proxy)
    if slot is not None and until > _shared_blocked_until(slot):
        try:
            _workday_shared_proxy_until[slot] = until
        except (IndexError, TypeError):
            pass


def _note_workday_proxy_rate_limit(proxy):
    """Park a throttled proxy, backing off further while it keeps answering 429."""
    slot = _workday_proxy_slot(proxy)
    strikes = _shared_count(0, slot) if slot is not None else 0
    strikes = strikes or _workday_proxy_strikes.get(proxy, 0)
    strikes += 1
    _workday_proxy_strikes[proxy] = strikes
    _set_shared_count(0, slot, strikes)
    cooldown = min(
        _WORKDAY_PROXY_COOLDOWN * (2 ** (strikes - 1)),
        _WORKDAY_PROXY_COOLDOWN_MAX,
    )
    _block_workday_proxy(proxy, time.monotonic() + cooldown)


def _host_refused_a_proxy(host):
    """True while some proxy is parked because this board refused it."""
    now = time.monotonic()
    return any(
        until > now
        for (_, blocked_host), until in _workday_host_blocked_until.items()
        if blocked_host == host
    )


def _park_workday_proxy_for_host(proxy, host, seconds):
    _workday_host_blocked_until[(proxy, host)] = time.monotonic() + seconds


def _refusing_hosts(proxy):
    """Board hashes that refused ``proxy`` since it last succeeded."""
    slot = _workday_proxy_slot(proxy)
    if slot is not None and _workday_shared_proxy_hosts is not None:
        start = slot * _WORKDAY_PROXY_HOST_LIMIT
        return {
            value
            for value in _workday_shared_proxy_hosts[start:start + _WORKDAY_PROXY_HOST_LIMIT]
            if value
        }
    return set(_workday_proxy_refusers.get(proxy, ()))


def _set_refusing_hosts(proxy, hosts):
    _workday_proxy_refusers[proxy] = set(hosts)
    slot = _workday_proxy_slot(proxy)
    if slot is None or _workday_shared_proxy_hosts is None:
        return
    values = sorted(hosts)[:_WORKDAY_PROXY_HOST_LIMIT]
    values += [0] * (_WORKDAY_PROXY_HOST_LIMIT - len(values))
    start = slot * _WORKDAY_PROXY_HOST_LIMIT
    _workday_shared_proxy_hosts[start:start + _WORKDAY_PROXY_HOST_LIMIT] = values


def _note_workday_proxy_host_rate_limit(proxy, host):
    """A board refused a proxy: park that pair, and the proxy if it is the IP."""
    strikes = _workday_host_strikes.get((proxy, host), 0) + 1
    _workday_host_strikes[(proxy, host)] = strikes
    cooldown = min(
        _WORKDAY_PROXY_COOLDOWN * (2 ** (strikes - 1)), _WORKDAY_PROXY_COOLDOWN_MAX
    )
    _park_workday_proxy_for_host(proxy, host, cooldown)
    zone = _workday_zone(host)
    if zone:
        until = time.monotonic() + cooldown
        if until > _workday_zone_blocked_for(proxy, zone):
            _set_workday_zone_blocked(proxy, zone, until)
    refusers = _refusing_hosts(proxy) | {zlib.crc32(host.encode("utf-8")) or 1}
    if len(refusers) >= _WORKDAY_PROXY_HOST_LIMIT:
        _note_workday_proxy_rate_limit(proxy)
        refusers = set()
    _set_refusing_hosts(proxy, refusers)


def _note_workday_proxy_failure(proxy):
    """Take a proxy out of rotation after its tunnel fails."""
    if not proxy:
        return
    slot = _workday_proxy_slot(proxy)
    failures = _shared_count(1, slot) if slot is not None else 0
    failures = failures or _workday_proxy_failures.get(proxy, 0)
    failures += 1
    _workday_proxy_failures[proxy] = failures
    _set_shared_count(1, slot, failures)
    cooldown = min(
        _WORKDAY_PROXY_FAILURE_COOLDOWN * (2 ** (failures - 1)),
        _WORKDAY_PROXY_FAILURE_COOLDOWN_MAX,
    )
    _block_workday_proxy(proxy, time.monotonic() + cooldown)


_workday_pool_dead_logged = False


def _workday_pool_is_dead():
    """True while every proxy is parked after failing to reach Workday.

    A proxy whose cooldown has run out gets probed again, so a renewed plan is
    picked up without a restart.
    """
    if not _WORKDAY_PROXIES:
        return False
    return all(
        max(_shared_count(1, slot), _workday_proxy_failures.get(proxy, 0)) > 0
        and _workday_proxy_is_blocked(proxy)
        for slot, proxy in enumerate(_WORKDAY_PROXIES)
    )


def _proxy_timeout(timeout):
    """``timeout`` with the connect part capped, so dead proxies fail fast."""
    connect, read = timeout if isinstance(timeout, tuple) else (timeout, timeout)
    cap = _WORKDAY_PROXY_CONNECT_TIMEOUT
    return (cap if connect is None else min(connect, cap), read)


def _note_workday_proxy_ok(proxy, host=None):
    """The proxy reached Workday, so its throttle and tunnel trouble are over."""
    if not proxy:
        return
    _workday_host_strikes.pop((proxy, host), None)
    _workday_host_blocked_until.pop((proxy, host), None)
    _workday_throttled_hosts.discard(host)
    zone = _workday_zone(host)
    if zone and _workday_zone_blocked_for(proxy, zone):
        _set_workday_zone_blocked(proxy, zone, 0.0)
    _set_refusing_hosts(proxy, ())
    _workday_proxy_strikes.pop(proxy, None)
    _workday_proxy_failures.pop(proxy, None)
    slot = _workday_proxy_slot(proxy)
    _set_shared_count(0, slot, 0)
    _set_shared_count(1, slot, 0)


def _is_proxy_auth_failure(exc):
    """True when the proxy rejected our credentials (HTTP 407)."""
    text = str(exc)
    return "407" in text or "Proxy Authentication Required" in text


def _note_workday_proxy_auth_failure(proxy, exc):
    """Park a proxy whose credentials were rejected; True once all are rejected."""
    _workday_proxy_auth_failed.add(proxy)
    failures = max(
        _shared_count(1, _workday_proxy_slot(proxy)),
        _workday_proxy_failures.get(proxy, 0),
    )
    _workday_proxy_failures[proxy] = failures + 1
    _set_shared_count(1, _workday_proxy_slot(proxy), failures + 1)
    _block_workday_proxy(
        proxy, time.monotonic() + _WORKDAY_PROXY_FAILURE_COOLDOWN_MAX
    )
    if set(_WORKDAY_PROXIES) <= _workday_proxy_auth_failed:
        _disable_workday_proxy(exc)
        return True
    logger.warning(
        "Workday proxy %s of %s rejected its credentials (407); parked",
        (_workday_proxy_slot(proxy) or 0) + 1,
        len(_WORKDAY_PROXIES),
    )
    return False


def _disable_workday_proxy(reason):
    """Stop using the pool for this process; every proxy would fail the same."""
    global _workday_proxy_disabled
    if not _workday_proxy_disabled:
        logger.warning(
            "Workday proxy pool disabled for this process (%s); "
            "falling back to direct egress",
            reason,
        )
    _workday_proxy_disabled = True


def _workday_is_blocked(host):
    return _workday_blocked_until.get(host, 0.0) > time.monotonic()


def _retry_after_seconds(response):
    """Seconds from a Retry-After header (number form), or 0."""
    try:
        value = (getattr(response, "headers", None) or {}).get("Retry-After")
        return max(0.0, float(value)) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _workday_note_rate_limit(host, response=None):
    """Skip this board for the cooldown, or longer if Workday asked for longer."""
    wait = max(_WORKDAY_429_COOLDOWN, _retry_after_seconds(response))
    _workday_blocked_until[host] = time.monotonic() + wait


def set_workday_budget(
    semaphore,
    requests_per_second=0.0,
    next_time=None,
    lock=None,
    proxy_until=None,
    proxy_counts=None,
    proxy_hosts=None,
    zone_until=None,
):
    """Pool initializer: cap concurrency and pace Workday requests across workers.

    ``requests_per_second`` is shared by every worker through ``next_time`` and
    ``lock`` (both created by the parent process). A value <= 0 disables pacing,
    which keeps standalone ``verify_scraper.py`` runs and tests unchanged.

    ``proxy_until`` and ``proxy_counts`` are optional shared arrays holding each
    proxy's cooldown deadline and its consecutive 429/tunnel-failure counts, and
    ``proxy_hosts`` the boards that refused it since its last success
    (``workday_proxy_host_slots()`` integers), and ``zone_until`` each proxy's
    deadline per shared-throttle zone (``workday_zone_slots()`` doubles). The
    parent passes them so proxy health is learned once per cycle instead of
    once per worker.
    """
    global _workday_slots, _workday_rate, _workday_next, _workday_lock
    global _workday_shared_proxy_until, _workday_shared_proxy_counts
    global _workday_shared_proxy_hosts, _workday_shared_zone_until
    _workday_shared_proxy_hosts = proxy_hosts
    _workday_shared_zone_until = zone_until
    _workday_slots = semaphore
    _workday_rate = max(0.0, float(requests_per_second or 0.0))
    _workday_next = next_time
    _workday_lock = lock
    _workday_shared_proxy_until = proxy_until
    _workday_shared_proxy_counts = proxy_counts


def workday_proxy_host_slots():
    """Size of the shared array of boards refusing each proxy."""
    return len(_WORKDAY_PROXIES) * _WORKDAY_PROXY_HOST_LIMIT


def set_workday_slots(semaphore):
    """Backward-compatible alias for callers that only cap concurrency."""
    set_workday_budget(semaphore)


def _wait_for_workday_slot(direct=False):
    """Reserve the next Workday request time and sleep until it is due.

    ``direct`` requests (no proxy) are spaced at least WORKDAY_DIRECT_GAP_SECONDS
    apart, shared by every worker, whatever the requests-per-second budget.
    """
    if _workday_next is None:
        return
    interval = 1.0 / _workday_rate if _workday_rate > 0 else 0.0
    if direct:
        interval = max(interval, _WORKDAY_DIRECT_GAP)
    if interval <= 0:
        return
    now = time.monotonic()
    if _workday_lock is not None:
        _workday_lock.acquire()
    try:
        scheduled = max(now, _workday_next.value)
        _workday_next.value = scheduled + interval
    finally:
        if _workday_lock is not None:
            _workday_lock.release()
    delay = scheduled - time.monotonic()
    if delay > 0:
        time.sleep(delay)


def begin_scraper_run(days_back, known_jobs=None):
    """Start a scraper run: fresh page cache, and skip pages older than days_back.

    ``known_jobs`` maps a Workday job key (see :func:`workday_job_key`) to the
    detail fields already in the database. The adapter answers those detail
    requests from the local copy instead of spending a proxy request, which is
    what keeps a 7-proxy pool usable across 278 Workday boards.
    """
    _run_state.update(
        active=True, days=days_back, pages={}, posted={}, known=known_jobs or {},
        skipped=0,
    )


def end_scraper_run():
    _run_state.update(active=False, days=None, pages={}, posted={}, known={}, skipped=0)


def workday_skipped_count():
    """Workday requests of the current run that were never sent (no free proxy)."""
    return _run_state["skipped"]


def _posted_age_days(posted_on):
    """'Posted Today' -> 0, 'Posted Yesterday' -> 1, 'Posted 5 Days Ago' -> 5, '30+' -> 31."""
    global _POSTED_RE
    import re
    if _POSTED_RE is None:
        _POSTED_RE = re.compile(r"(\d+)\+?\s+days?\s+ago", re.I)
    text = (posted_on or "").lower()
    if "today" in text:
        return 0
    if "yesterday" in text:
        return 1
    match = _POSTED_RE.search(text)
    if not match:
        return None
    return int(match.group(1)) + (1 if "+" in text else 0)


def _job_key(url):
    """(host, '/job/...') for a Workday job page or search result path."""
    from urllib.parse import urlparse
    parsed = urlparse(url)
    path = parsed.path
    index = path.find("/job/")
    return (parsed.hostname, path[index:]) if index >= 0 else None


def workday_job_key(url):
    """Public form of :func:`_job_key` used by the scheduler when loading cached jobs."""
    return _job_key(url)


def _workday_use_curl():
    """WORKDAY_TRANSPORT=curl and curl is installed (otherwise python requests, as before)."""
    from app.scrapers import workday_curl as _wc

    if _wc.transport() != "curl":
        return False
    if not _wc.curl_available():
        logger.warning("WORKDAY_TRANSPORT=curl but curl is not installed; using python requests")
        return False
    return True


def _install_http_retries():
    """Retry transient failures for every HTTPS request the scrapers make.

    Career sites (Workday especially) intermittently answer 429/500/502/503/504/520
    or time out on single job pages. Each scraper calls requests.get/post, which
    builds a fresh Session per call, so mounting the adapter in Session.__init__
    covers all of them without editing each module. Only https:// is mounted: the
    dashboard's http://localhost API calls are untouched.
    """
    import copy
    import html
    import json
    from datetime import datetime, timedelta

    import requests
    from requests.adapters import HTTPAdapter
    from urllib.parse import urlparse
    from urllib3.util.retry import Retry

    from app.scrapers import workday_curl

    if getattr(requests.Session, "_scraper_retries_installed", False):
        return

    retry_kwargs = dict(
        total=4,
        connect=2,
        read=2,
        status=4,
        backoff_factor=2,  # waits 0s, 4s, 8s, 16s between attempts
        allowed_methods=None,  # Workday job searches are read-only POSTs
        respect_retry_after_header=True,
        raise_on_status=False,  # hand the final response back; raise_for_status still reports it
    )
    # Every host keeps the historical 429 retry, including non-Workday boards
    # that share a CDN. Under a Workday proxy pool a 429 means "this IP is
    # done": the adapter cools that proxy and the next request rotates to
    # another one, so retrying the same IP first would just burn its budget.
    retry = Retry(
        status_forcelist=(429, 500, 502, 503, 504, 520), **retry_kwargs
    )
    # Pooled Workday requests handle 429 and proxy/timeout failures themselves:
    # retrying a read timeout on the same proxy just stalls the worker, so let
    # the adapter see it immediately and rotate to the next proxy.
    pool_retry = Retry(
        status_forcelist=(500, 502, 503, 504, 520),
        # other=0: a refused CONNECT (402) counts as "other" and would
        # otherwise be retried with backoff on the same dead proxy.
        **dict(retry_kwargs, connect=0, read=0, other=0),
    )

    def stand_in_page(request, age_days):
        posted = (datetime.utcnow() - timedelta(days=age_days)).strftime("%Y-%m-%d")
        body = (
            '<html><head><script type="application/ld+json">'
            + json.dumps({"@type": "JobPosting", "datePosted": posted, "description": ""})
            + f'</script><meta property="og:article:published_time" content="{posted}"></head></html>'
        )
        response = requests.Response()
        response.status_code = 200
        response._content = body.encode("utf-8")
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response.encoding = "utf-8"
        response.url = request.url
        response.request = request
        return response

    def known_job_page(request, job_key, known):
        """Answer a detail GET from the database copy instead of the network.

        The search result's relative ``postedOn`` is newer than the stored date
        when Workday re-posts an old requisition, so take the later of the two
        just like the real page would report.
        """
        posted = known.get("datePosted")
        age = _run_state["posted"].get(job_key)
        if age is not None:
            age_date = (datetime.utcnow() - timedelta(days=age)).strftime("%Y-%m-%d")
            posted = max(posted, age_date) if posted else age_date
        if not posted:
            return None
        employment_type = html.escape(known.get("employmentType") or "", quote=True)
        body = (
            '<html><head><script type="application/ld+json">'
            + json.dumps(
                {
                    "@type": "JobPosting",
                    "datePosted": posted,
                    "employmentType": known.get("employmentType") or "",
                    "description": "",
                }
            )
            + f'</script><meta property="og:article:published_time" content="{posted}">'
            + '<meta name="description" content="">'
            + f'<meta name="employmentType" content="{employment_type}">'
            + f'<meta name="workdayEmploymentType" content="{employment_type}">'
            + '<meta property="og:description" content=""></head></html>'
        )
        response = requests.Response()
        response.status_code = 200
        response._content = body.encode("utf-8")
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response.encoding = "utf-8"
        response.url = request.url
        response.request = request
        return response

    def local_response(request, status, reason):
        response = requests.Response()
        response.status_code = status
        response.reason = reason
        response._content = reason.encode("utf-8")
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        response.encoding = "utf-8"
        response.url = request.url
        response.request = request
        return response

    def cooldown_response(request):
        return local_response(
            request, 429, "Too Many Requests (Workday board is throttling us)"
        )

    def skipped_response(request):
        _run_state["skipped"] += 1
        return local_response(
            request, WORKDAY_SKIPPED_STATUS, "Workday request skipped, no proxy free"
        )

    class ScraperAdapter(HTTPAdapter):
        def send(self, request, **kwargs):
            if kwargs.get("timeout") is None:
                kwargs["timeout"] = _HTTP_DEFAULT_TIMEOUT
            host = urlparse(request.url).hostname or ""
            workday = host.endswith(_WORKDAY_HOSTS)
            in_run = _run_state["active"]
            is_page = workday and request.method == "GET" and "/job/" in request.url

            if is_page and in_run:
                cached = _run_state["pages"].get(request.url)
                if cached is not None:
                    response = copy.copy(cached)
                    response.request = request
                    return response
                job_key = _job_key(request.url)
                known = _run_state["known"].get(job_key) if job_key else None
                if known is not None:
                    response = known_job_page(request, job_key, known)
                    if response is not None:
                        return response
                age = _run_state["posted"].get(job_key)
                if age is not None and _run_state["days"] is not None and age > _run_state["days"] + 1:
                    return stand_in_page(request, age)

            pool_mode = (
                workday
                and len(_WORKDAY_PROXIES) > 1
                and not _workday_proxy_disabled
            )
            attempts = _WORKDAY_PROXY_ATTEMPTS if pool_mode else 1
            if pool_mode and host in _workday_throttled_hosts:
                attempts = 1
            direct_fallback = False
            # A tunnel that never opens costs Workday nothing, so one pass over
            # the pool does not count against the attempt limit.
            free_failures = len(_WORKDAY_PROXIES) if pool_mode else 0
            waited = 0.0
            response = None
            timed_out = None
            while True:
                if pool_mode and not direct_fallback and _workday_pool_is_dead():
                    # No quota (402), bad login or unreachable: waiting cannot
                    # help, so use direct egress.
                    global _workday_pool_dead_logged
                    if not _workday_pool_dead_logged:
                        logger.warning("All Workday proxies are failing; going direct")
                        _workday_pool_dead_logged = True
                    direct_fallback = True
                use_pool = pool_mode and not direct_fallback and not _workday_proxy_disabled
                proxy = _next_workday_proxy(host) if use_pool else None
                if use_pool and proxy is None:
                    # Every proxy is cooling down. Direct egress is what
                    # Workday is throttling in the first place, so wait for
                    # the first free proxy instead of spending a request that
                    # cannot succeed.
                    wait = _workday_proxy_wait_seconds(host)
                    refused = _host_refused_a_proxy(host)
                    limit = _WORKDAY_HOST_MAX_WAIT if refused else _WORKDAY_PROXY_MAX_WAIT
                    if wait > 0 and waited + wait <= limit:
                        time.sleep(wait)
                        waited += wait
                        continue
                    # Report what actually happened: the site's own answer, a
                    # timeout, a board that refused us, or nothing sent at all.
                    if response is not None:
                        return response
                    if timed_out is not None:
                        raise timed_out
                    if refused:
                        return cooldown_response(request)
                    return skipped_response(request)
                if workday and not use_pool and _workday_is_blocked(host):
                    return cooldown_response(request)
                if workday:
                    browser_headers_for_workday(request)
                    # Direct, or through the one proxy there is: every request
                    # comes from a single address, so space them out.
                    _wait_for_workday_slot(direct=not use_pool)
                slots = _workday_slots if workday else None
                if slots is not None:
                    slots.acquire()
                send_kwargs = dict(kwargs)
                chosen = None
                if (
                    workday
                    and _WORKDAY_PROXIES
                    and not _workday_proxy_disabled
                    and not direct_fallback
                ):
                    chosen = proxy or _WORKDAY_PROXIES[0]
                    send_kwargs["proxies"] = {"http": chosen, "https": chosen}
                    if pool_mode:
                        send_kwargs["timeout"] = _proxy_timeout(kwargs["timeout"])
                try:
                    if workday and chosen is None and _workday_use_curl():
                        response = workday_curl.curl_send(request, send_kwargs.get("timeout"))
                    else:
                        response = super().send(request, **send_kwargs)
                except requests.exceptions.ProxyError as exc:
                    if chosen is None:
                        raise
                    if free_failures > 0:
                        free_failures -= 1
                    else:
                        attempts -= 1
                    if _is_proxy_auth_failure(exc):
                        # 407: this proxy's credentials are bad. Only when
                        # every proxy is rejected is direct egress the last
                        # resort; otherwise rotate to the next proxy.
                        if _note_workday_proxy_auth_failure(chosen, exc):
                            direct_fallback = True
                            continue
                    else:
                        _note_workday_proxy_failure(chosen)
                    if attempts <= 0:
                        if pool_mode and not _workday_pool_is_dead():
                            return skipped_response(request)
                        direct_fallback = True
                    continue
                except requests.exceptions.SSLError:
                    raise
                except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                    # requests reports a read timeout with retries disabled as
                    # a plain ConnectionError, so both are handled here.
                    if chosen is None:
                        raise
                    if (
                        isinstance(exc, requests.exceptions.ConnectTimeout)
                        and free_failures > 0
                    ):
                        free_failures -= 1
                    else:
                        attempts -= 1
                    if isinstance(exc, requests.exceptions.ConnectTimeout):
                        # The tunnel never opened: the proxy is at fault.
                        _note_workday_proxy_failure(chosen)
                    else:
                        # Slow or dropped answer: may be the board, so only
                        # avoid this pairing for a while.
                        _park_workday_proxy_for_host(chosen, host, _WORKDAY_PROXY_COOLDOWN)
                    if attempts <= 0:
                        if pool_mode and not _workday_pool_is_dead():
                            raise
                        direct_fallback = True
                    timed_out = exc
                    continue
                finally:
                    if slots is not None:
                        slots.release()
                if not (workday and response.status_code == 429):
                    if chosen is not None:
                        _note_workday_proxy_ok(chosen, host)
                    break
                if chosen is not None:
                    # One IP is over budget; cool it and retry the same
                    # request on another proxy instead of dropping this role.
                    if pool_mode:
                        _note_workday_proxy_host_rate_limit(chosen, host)
                    else:
                        _note_workday_proxy_rate_limit(chosen)
                    attempts -= 1
                    if attempts > 0 and not _workday_proxy_disabled:
                        continue
                    if pool_mode:
                        # Three different IPs throttled means the board itself
                        # is the problem. Report the 429 and probe it with a
                        # single attempt until it answers again.
                        _workday_throttled_hosts.add(host)
                        break
                    direct_fallback = True
                    continue
                _workday_note_rate_limit(host, response)
                break
            if workday and in_run and response.status_code == 200:
                if is_page:
                    response.content  # read the body now so the cached copy keeps it
                    _run_state["pages"][request.url] = response
                elif request.method == "POST" and "/wday/cxs/" in request.url:
                    try:
                        for posting in response.json().get("jobPostings", []):
                            key = _job_key(f"https://{host}{posting.get('externalPath', '')}")
                            age = _posted_age_days(posting.get("postedOn"))
                            if key and age is not None:
                                _run_state["posted"][key] = age
                    except ValueError:
                        pass
            return response

    original_init = requests.Session.__init__
    original_get_adapter = requests.Session.get_adapter

    def init_with_retries(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self.mount("https://", ScraperAdapter(max_retries=retry))
        self._workday_pool_adapter = ScraperAdapter(max_retries=pool_retry)

    def get_adapter_with_pool(self, url):
        """Workday requests never get the adapter's quick 429 retry.

        urllib3 retries a 429 inside one send (0s, 4s, 8s, 16s), past the
        spacing above, so a board that just refused us got four more requests
        in half a minute. The adapter already handles a 429 itself: it rotates
        to another proxy in a pool, and otherwise rests the board for
        WORKDAY_429_COOLDOWN_SECONDS (longer if Workday sends Retry-After).
        """
        host = urlparse(url).hostname or ""
        if host.endswith(_WORKDAY_HOSTS):
            return self._workday_pool_adapter
        return original_get_adapter(self, url)

    requests.Session.__init__ = init_with_retries
    requests.Session.get_adapter = get_adapter_with_pool
    requests.Session._scraper_retries_installed = True


_install_http_retries()

# Role validation has been removed

# Dictionary to store scraper functions
scrapers = {}

# Simple pass-through decorator (role filtering removed)
def apply_role_filtering(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        # Just call the original function without any filtering
        return func(*args, **kwargs)

    return wrapper

# Only load scrapers in non-test environment or when explicitly requested
if not is_test or 'pytest' not in sys.modules:
    # Get all Python files in the scrapers directory
    scraper_dir = os.path.dirname(__file__)
    for filename in os.listdir(scraper_dir):
        if filename.endswith(".py") and filename != "__init__.py" and filename != "base.py":
            module_name = filename[:-3]  # Remove '.py' extension

            try:
                # Import the module
                module = importlib.import_module(f"app.scrapers.{module_name}")

                # Look for get_*_jobs functions
                for name, func in inspect.getmembers(module, inspect.isfunction):
                    if name == f"get_{module_name}_jobs":
                        # Apply role filtering to the scraper function
                        decorated_func = apply_role_filtering(func)
                        scrapers[module_name] = decorated_func
                        logger.info(f"Found scraper: {module_name}")

            except ImportError as e:
                logger.error(f"Error importing scraper {module_name}: {e}")
            except Exception as e:
                logger.error(f"Unexpected error with scraper {module_name}: {e}")

# Function to get all available scrapers
def get_all_scrapers():
    """Returns a dictionary of all available scrapers with their names as keys"""
    return scrapers

# Export specific scrapers for backward compatibility
try:
    from app.scrapers.salesforce import get_salesforce_jobs
    # Apply role filtering to the export as well
    get_salesforce_jobs = apply_role_filtering(get_salesforce_jobs)
except ImportError:
    pass
