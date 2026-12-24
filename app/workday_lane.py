"""
Workday lane: every Workday board, one at a time, all day, from the server's own address.

Why: Workday refuses the server when the tracker sends a burst (two cycles a
day of ~2,000 searches and job pages), but single requests spaced 30 seconds
apart got through 5 times out of 6 in a Dec 2026 test from the same server.
So instead of scraping all ~280 Workday boards in the 4 AM and 1 PM cycles,
this lane visits one board at a time around the clock:

- each visit runs only a few of the role searches (WORKDAY_LANE_QUERIES_PER_VISIT,
  default 2), rotating through all seven over the board's next visits;
- every Workday request in a visit is spaced WORKDAY_LANE_GAP_SECONDS apart
  (default 30), and the lane waits WORKDAY_LANE_BOARD_PAUSE_SECONDS (default 30)
  between boards;
- when a visit is refused (HTTP 429), the whole lane rests: 10 minutes, then
  20, 40, up to 60, and back to normal after the next clean visit.

Each visit runs scripts/run_one_scraper.py in its own process and records the
result like a normal cycle does (jobs, ScraperRun row, dashboard health).
Workday boards never mark jobs inactive on absence, so a partial set of
searches is safe.

While the lane is alive (its state file was written in the last
LANE_STALE_SECONDS), the scheduler's cycles skip Workday boards. If the lane
stops, the next cycle scrapes them again as before.

Run it:
    python -m app.workday_lane --once      # one visit, then exit
    python -m app.workday_lane --loop      # the service (job-tracker-workday-lane.service)
    python -m app.workday_lane --status    # where the lane is and how visits went
"""
import argparse
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger("job_tracker.workday_lane")

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = Path(os.getenv("WORKDAY_LANE_STATE", str(Path.home() / ".job_tracker" / "workday_lane.json")))
LANE_STALE_SECONDS = 30 * 60

GAP_SECONDS = float(os.getenv("WORKDAY_LANE_GAP_SECONDS", "30"))
QUERIES_PER_VISIT = max(1, int(os.getenv("WORKDAY_LANE_QUERIES_PER_VISIT", "2")))
BOARD_PAUSE_SECONDS = float(os.getenv("WORKDAY_LANE_BOARD_PAUSE_SECONDS", "30"))
REST_SECONDS = float(os.getenv("WORKDAY_LANE_REST_SECONDS", "600"))
REST_MAX_SECONDS = float(os.getenv("WORKDAY_LANE_REST_MAX_SECONDS", "3600"))
VISIT_TIMEOUT_SECONDS = float(os.getenv("WORKDAY_LANE_VISIT_TIMEOUT_SECONDS", "1800"))
DAYS_BACK = int(os.getenv("WORKDAY_LANE_DAYS", "7"))
RECENT_VISITS = 50
TRANSPORT = os.getenv("WORKDAY_LANE_TRANSPORT", "curl").strip().lower() or "requests"


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def load_state(path: Path = STATE_FILE) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict, path: Path = STATE_FILE, now: Optional[float] = None) -> None:
    state["updated_at"] = now if now is not None else time.time()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".workday_lane.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def lane_is_active(path: Path = STATE_FILE, now: Optional[float] = None,
                   max_age: float = LANE_STALE_SECONDS) -> bool:
    """True while the lane is running: its state was written recently."""
    if os.getenv("WORKDAY_LANE_ENABLED", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    state = load_state(path)
    try:
        age = (now if now is not None else time.time()) - float(state.get("updated_at", 0))
    except (TypeError, ValueError):
        return False
    return 0 <= age <= max_age


# ---------------------------------------------------------------------------
# Choosing the next visit and resting after refusals
# ---------------------------------------------------------------------------
def next_visit(boards: Sequence[str], queries: Sequence[str], state: dict,
               per_visit: int = QUERIES_PER_VISIT) -> Tuple[str, List[str]]:
    """The next board and the searches to run there; advances ``state``."""
    if not boards:
        raise ValueError("no Workday boards")
    index = int(state.get("board_index", 0)) % len(boards)
    board = boards[index]
    offsets = state.setdefault("query_offset", {})
    start = int(offsets.get(board, 0)) % len(queries)
    count = min(per_visit, len(queries))
    picked = [queries[(start + i) % len(queries)] for i in range(count)]
    offsets[board] = (start + count) % len(queries)
    state["board_index"] = (index + 1) % len(boards)
    return board, picked


def rest_after(state: dict, refused: bool, now: float,
               base: float = REST_SECONDS, cap: float = REST_MAX_SECONDS) -> float:
    """Update the rest after a visit; returns seconds to rest (0 when none)."""
    if not refused:
        state["strikes"] = 0
        state["rest_until"] = 0
        return 0.0
    strikes = int(state.get("strikes", 0)) + 1
    state["strikes"] = strikes
    seconds = min(base * (2 ** (strikes - 1)), cap)
    state["rest_until"] = now + seconds
    return seconds


def record_visit(state: dict, visit: dict) -> None:
    recent = state.setdefault("recent", [])
    recent.append(visit)
    del recent[:-RECENT_VISITS]


# ---------------------------------------------------------------------------
# One visit
# ---------------------------------------------------------------------------
def run_visit(board: str, queries: Sequence[str], runner: Callable = subprocess.run,
              gap: float = GAP_SECONDS, days: int = DAYS_BACK,
              timeout: float = VISIT_TIMEOUT_SECONDS) -> dict:
    """Run one board with these searches in its own process; returns its summary."""
    env = dict(os.environ)
    env.update({
        "WORKDAY_DIRECT_GAP_SECONDS": str(gap),
        "WORKDAY_MAX_CONCURRENCY": "1",
        "PYTHONUNBUFFERED": "1",
    })
    # The paid proxy pool is dead; going direct is the point of the lane. Empty
    # (not unset) so the tracker's .env can't fill them back in.
    env["WORKDAY_PROXY_URLS"] = ""
    env["WORKDAY_PROXY_URL"] = ""
    # The Dec 24 fetch lab: curl was refused least from the server
    # (app/scrapers/workday_curl.py). WORKDAY_LANE_TRANSPORT=requests goes back.
    env["WORKDAY_TRANSPORT"] = TRANSPORT
    cmd = [sys.executable, str(ROOT / "scripts" / "run_one_scraper.py"), board,
           "--days", str(days), "--roles", "|".join(queries), "--json"]
    try:
        done = runner(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"board": board, "status": "timeout", "rate_limited": False, "jobs": 0}
    summary = None
    for line in reversed((done.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{") and '"rate_limited"' in line:
            try:
                summary = json.loads(line)
                break
            except ValueError:
                continue
    if summary is None:
        tail = ((done.stderr or "") + (done.stdout or "")).strip().splitlines()[-1:] or [""]
        return {"board": board, "status": "crashed", "rate_limited": False, "jobs": 0,
                "note": tail[0][:200]}
    summary["board"] = board
    return summary


# ---------------------------------------------------------------------------
# Loop
# ---------------------------------------------------------------------------
def workday_boards() -> List[str]:
    from app.scrapers import get_all_scrapers, is_workday_scraper

    return sorted(name for name in get_all_scrapers() if is_workday_scraper(name))


def workday_queries() -> List[str]:
    from app.scheduler.jobs import WORKDAY_ROLE_QUERIES

    return list(WORKDAY_ROLE_QUERIES)


def step(state: dict, boards: Sequence[str], queries: Sequence[str],
         visit: Callable = run_visit, now: Callable = time.time) -> float:
    """One turn of the lane. Returns how long to sleep before the next turn."""
    t = now()
    rest_until = float(state.get("rest_until", 0) or 0)
    if t < rest_until:
        return min(rest_until - t, 60.0)
    board, picked = next_visit(boards, queries, state)
    started = now()
    result = visit(board, picked)
    refused = bool(result.get("rate_limited"))
    rested = rest_after(state, refused, now())
    record_visit(state, {
        "at": round(started), "board": board, "queries": picked,
        "status": result.get("status"), "jobs": result.get("jobs", 0),
        "added": result.get("added"), "refused": refused,
        "seconds": round(now() - started),
    })
    if refused:
        logger.warning("%s refused (429); lane rests %d min", board, rested // 60)
        return min(rested, 60.0)
    return BOARD_PAUSE_SECONDS


def run_loop(path: Path = STATE_FILE, once: bool = False) -> None:
    boards, queries = workday_boards(), workday_queries()
    logger.info("Workday lane: %d boards, %d searches, %d per visit, %ss apart, via %s",
                len(boards), len(queries), QUERIES_PER_VISIT, GAP_SECONDS, TRANSPORT)
    visits_before = len(load_state(path).get("recent", []))
    while True:
        state = load_state(path)
        delay = step(state, boards, queries)
        save_state(state, path)
        if once and len(state.get("recent", [])) != visits_before:
            return
        time.sleep(delay)


def status_text(state: dict, boards: int, now: Optional[float] = None) -> str:
    now = now if now is not None else time.time()
    recent = state.get("recent", [])
    lines = [
        f"boards {boards}, next board #{state.get('board_index', 0)}, "
        f"last update {int(now - float(state.get('updated_at', 0) or 0))}s ago",
        f"resting {max(0, int(float(state.get('rest_until', 0) or 0) - now))}s, strikes {state.get('strikes', 0)}",
    ]
    if recent:
        refused = sum(1 for v in recent if v.get("refused"))
        jobs = sum(int(v.get("jobs") or 0) for v in recent)
        lines.append(f"last {len(recent)} visits: {len(recent) - refused} clean, {refused} refused, {jobs} jobs seen")
        for v in recent[-8:]:
            lines.append(f"  {v.get('board'):24s} {str(v.get('status')):10s} jobs {v.get('jobs')}"
                         f"{'  REFUSED' if v.get('refused') else ''}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--loop", action="store_true")
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--status", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("job_tracker.database").setLevel(logging.WARNING)
    if args.status:
        print(status_text(load_state(), len(workday_boards())))
        return
    run_loop(once=args.once)


if __name__ == "__main__":
    main()
