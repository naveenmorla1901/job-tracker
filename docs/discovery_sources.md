# New job sources (discovery importer)

`app/discovery_feed.py` + `scripts/import_discovery.py` add DS / ML / AI postings
from places no company scraper reads. Rows carry `raw_data.found_by` and show on
the Newest DS/ML/AI page with a tag:

| found_by | tag | what |
|---|---|---|
| `ats_sweep` | NEW SRC | every public Greenhouse, Lever and Ashby board in the upstreamit slug list (~33,800 boards after removing the ~700 the scrapers already read) |
| `hn` | HN | "Ask HN: Who is hiring?" top-level comments (current month) and YC job posts, via the Algolia HN API |
| `workable` | WK | Workable's cross-company search (jobs.workable.com), US, 6 queries |
| `open_feed` | FEED | Paylocity and BambooHR rows from the free daily job-board-data feed on GitHub (once a day; Workable and iCIMS rows left out because their dates are unreliable) |

How the sweep stays light: one request at a time per ATS, 0.8 s apart for Greenhouse
and Ashby and 0.5 s for Lever (`DISCOVERY_PACE_GREENHOUSE` etc. override); a 429 rests
that ATS for Retry-After (60 s to 15 min), doubles its gap for the rest of the run, and
the refused board gets one more try after the rest, or waits for the next run. Boards
that showed a DS/ML/AI title in the last 21 days are "hot" and read again after 3 hours;
the rest are read oldest first every 12 hours. A 404 board rests 30 days, doubling on
each repeat up to 180. State: `~/.job_tracker/discovery_state.json`.

Dec 26 full count (dry run, 8 unpaced workers): 7,278 boards answered, 10,380 gone
(Lever 6,661, Ashby 2,978, Greenhouse 741), 16,168 refused with 429. About 23,400 boards
are live; at the pacing above one full pass takes about 3.5 hours of run time
(Greenhouse is the long one: ~15,400 boards x 0.8 s), so about five 45-minute hourly runs.

Same rules as the changedetection importer: never touches an existing row, never
marks anything inactive, matches existing rows by link (both Greenhouse hosts), id,
or company + title.

    python scripts/import_discovery.py --dry-run --measure --full   # first measure, writes no jobs
    python scripts/import_discovery.py --dry-run --measure          # one normal run, writes no jobs
    python scripts/import_discovery.py                              # add the jobs (cron does this)
    python scripts/import_discovery.py --sources hn --dry-run --measure --csv /tmp/hn.csv

`--csv` writes the new rows in the job-feed Fresh Jobs sheet columns.
Off switch: `sudo rm /etc/cron.d/job-tracker-discovery`. Remove what it added:
`DELETE FROM jobs WHERE raw_data->>'found_by' IN ('ats_sweep','hn','workable');`
