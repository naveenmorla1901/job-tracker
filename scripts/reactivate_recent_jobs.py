"""Reactivate recent jobs that a partially-scraped run wrongly hid.

``record_scraper_result`` used to mark every stored job missing from a run's
output as inactive. A Workday run that hit 429s on six of seven role searches
therefore hid all but the handful of jobs it managed to fetch. This restores
inactive jobs posted inside the retention window; a later clean run can mark
them inactive again if they are genuinely gone.

    python scripts/reactivate_recent_jobs.py --days 8
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.db.database import get_db
from app.db.models import Job


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument(
        "--dry-run", action="store_true", help="count matching jobs without changing them"
    )
    args = parser.parse_args(argv)

    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    db = next(get_db())
    try:
        query = db.query(Job).filter(
            Job.is_active.is_(False),
            Job.date_posted >= cutoff.replace(tzinfo=None),
        )
        count = query.count()
        if not args.dry_run:
            query.update({Job.is_active: True}, synchronize_session=False)
            db.commit()
    finally:
        db.close()
    print(
        "{} {} job(s) posted since {}".format(
            "would reactivate" if args.dry_run else "reactivated",
            count,
            cutoff.date().isoformat(),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
