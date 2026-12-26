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

How the sweep stays light: boards that showed a DS/ML/AI title in the last 21 days
are "hot" and read every run; the rest are read oldest first, at most 3,500 a run,
so each comes round about every 12 hours. 404 boards rest a week. A 429 from an ATS
rests that ATS for the rest of the run. State: `~/.job_tracker/discovery_state.json`.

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
