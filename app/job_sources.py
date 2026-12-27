"""Where a job row came from, when it wasn't a regular scrape.

Kept apart from the importers so the database layer and the API can read the
marker without importing scraper code.
"""

# raw_data key naming who first found the job; absent for ordinary scrapes.
FOUND_BY_KEY = "found_by"

# changedetection.io watching a Workday board the tracker couldn't scrape.
SOURCE_CHANGEDETECTION = "changedetection"

# Public Greenhouse / Lever / Ashby boards no tracker scraper reads (app/discovery_feed.py).
SOURCE_ATS_SWEEP = "ats_sweep"

# Hacker News "Who is hiring?" comments and YC job posts.
SOURCE_HN = "hn"

# Workable's cross-company job search.
SOURCE_WORKABLE = "workable"

# Paylocity and BambooHR rows from the free daily job-board-data feed on GitHub.
SOURCE_OPEN_FEED = "open_feed"

SOURCES = (SOURCE_CHANGEDETECTION, SOURCE_ATS_SWEEP, SOURCE_HN, SOURCE_WORKABLE, SOURCE_OPEN_FEED)
