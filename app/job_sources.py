"""Where a job row came from, when it wasn't a regular scrape.

Kept apart from the importers so the database layer and the API can read the
marker without importing scraper code.
"""

# raw_data key naming who first found the job; absent for ordinary scrapes.
FOUND_BY_KEY = "found_by"

# changedetection.io watching a Workday board the tracker couldn't scrape.
SOURCE_CHANGEDETECTION = "changedetection"

SOURCES = (SOURCE_CHANGEDETECTION,)
