"""Probe a careers URL and report the ATS that actually serves it.

Workday tenants move pods and site slugs are case-sensitive, so a 404/410 in
production is often a moved board rather than a parser bug. This prints the
same JSON the sheet audit uses: final URL, status, ATS, and Workday
tenant/host/site.

    python scripts/probe_board.py https://acme.wd1.myworkdayjobs.com/en-US/acme
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from job_portal_sheet import probe_url  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("url", help="careers page or board URL")
    parser.add_argument("--json-out")
    args = parser.parse_args(argv)

    try:
        result = probe_url(args.url)
    except Exception as exc:  # network errors are the caller's diagnosis
        print(
            "Probe failed: {}: {}".format(type(exc).__name__, exc), file=sys.stderr
        )
        return 2

    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.json_out:
        Path(args.json_out).write_text(text, encoding="utf-8")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
