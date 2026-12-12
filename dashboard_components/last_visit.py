"""
"New since my last visit" bookkeeping for the dashboard.

The time of each visitor's previous visit is kept in a small JSON file on the
dashboard host (``~/.job_tracker/dashboard_last_visit.json``, or
``JOB_TRACKER_LAST_VISIT_FILE``), keyed by the signed-in email or
"anonymous". No schema change is needed and nothing is stored in the browser.

A Streamlit session reads the stored time once and keeps it as its baseline,
so the "new" set stays stable while you click around; the file is updated to
"now" at the same moment, which becomes the baseline of the next visit.
"""
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("job_tracker.dashboard.last_visit")

DEFAULT_FILE = Path.home() / ".job_tracker" / "dashboard_last_visit.json"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _path() -> Path:
    return Path(os.environ.get("JOB_TRACKER_LAST_VISIT_FILE") or DEFAULT_FILE).expanduser()


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_last_visit(user_key: str, path: Optional[Path] = None) -> Optional[datetime]:
    value = _read(path or _path()).get(user_key)
    try:
        return datetime.strptime(value, TIME_FORMAT) if value else None
    except ValueError:
        return None


def write_last_visit(user_key: str, when: datetime, path: Optional[Path] = None) -> None:
    path = path or _path()
    try:
        data = _read(path)
        data[user_key] = when.strftime(TIME_FORMAT)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(str(tmp), str(path))
    except OSError as exc:
        logger.warning("Could not save last visit time: %s", exc)


def session_baseline(session_state, user_key: str, now: Optional[datetime] = None,
                     path: Optional[Path] = None) -> Optional[datetime]:
    """This session's "last visit" (naive UTC), recording the current visit once."""
    state_key = f"last_visit_baseline::{user_key}"
    if state_key not in session_state:
        now = now or datetime.utcnow()
        session_state[state_key] = read_last_visit(user_key, path)
        write_last_visit(user_key, now, path)
    return session_state[state_key]


def mark_all_seen(session_state, user_key: str, now: Optional[datetime] = None,
                  path: Optional[Path] = None) -> datetime:
    """Reset the baseline to now ("mark everything as seen")."""
    now = now or datetime.utcnow()
    session_state[f"last_visit_baseline::{user_key}"] = now
    write_last_visit(user_key, now, path)
    return now
