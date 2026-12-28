"""Enter the sheet connector's link and key for the fast watcher, at hidden prompts.

Run it yourself on the server, in a terminal (ssh -t), never through a chat:

    cd /home/ubuntu/job-tracker && venv/bin/python scripts/fastwatch_set_sheet.py

It writes SHEET_CONNECTOR_URL, SHEET_CONNECTOR_KEY and FAST_WATCH_OUTREACH_TAB=false
to ~/.job_tracker/alerts.env (mode 600; every other line is kept), prints
neither value, then runs ``python -m app.fast_watch --check``.
"""
import getpass
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
FIXED = {"FAST_WATCH_OUTREACH_TAB": "false"}  # outreach already runs from Applied Jobs rows


def merge_settings(text: str, values: Dict[str, str]) -> str:
    """The file's lines with each key in ``values`` set once (replaced in place, or added at the end)."""
    out: List[str] = []
    done = set()
    for line in text.splitlines():
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else ""
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if key in values:
            if key not in done:
                out.append(f"{key}={values[key]}")
                done.add(key)
            continue
        out.append(line)
    for key, value in values.items():
        if key not in done:
            out.append(f"{key}={value}")
    return "\n".join(out) + "\n"


def problem_with(name: str, value: str) -> str:
    if not value:
        return f"{name} is empty"
    if any(ch in value for ch in "\r\n") or value != value.strip():
        return f"{name} has spaces or line breaks at an end"
    if value[0] in "\"'" or value[-1] in "\"'":
        return f"{name} starts or ends with a quote mark; paste it without quotes"
    if name == "SHEET_CONNECTOR_URL" and not value.startswith("https://script.google.com/"):
        return "SHEET_CONNECTOR_URL should start with https://script.google.com/"
    return ""


def write_settings(path: Path, values: Dict[str, str]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        old = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        old = ""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".alerts", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(merge_settings(old, values))
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    os.chmod(str(path), 0o600)


def main() -> int:
    if not sys.stdin.isatty():
        print("Run this in a terminal (ssh -t ...), so the link and key can be typed at hidden prompts.")
        return 2
    path = Path(os.environ.get("JOB_ALERTS_CONFIG") or Path.home() / ".job_tracker" / "alerts.env").expanduser()
    print(f"Settings file: {path}")
    print("Paste each value and press Enter. Nothing shows while you paste.")
    values = {}
    for name, label in (("SHEET_CONNECTOR_URL", "Sheet connector link (the web app URL in the extension popup)"),
                        ("SHEET_CONNECTOR_KEY", "Sheet connector key")):
        value = getpass.getpass(f"{label}: ").strip()
        problem = problem_with(name, value)
        if problem:
            print(f"Not saved: {problem}. Run the script again.")
            return 1
        values[name] = value
    values.update(FIXED)
    write_settings(path, values)
    print(f"Saved the link and key (not shown) and FAST_WATCH_OUTREACH_TAB=false. File mode: "
          f"{oct(path.stat().st_mode & 0o777)}")
    print("Checking the settings (read-only, sends nothing):")
    return subprocess.call([sys.executable, "-m", "app.fast_watch", "--check"], cwd=str(ROOT))


if __name__ == "__main__":
    sys.exit(main())
