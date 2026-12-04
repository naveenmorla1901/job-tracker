#!/bin/bash
# Kill scraper-cycle processes that outlived their run.
#
# Killing a ProcessPoolExecutor parent does not kill its workers: they are
# reparented to init and stay resident (about 75 MB each). Two hand-started
# cycles ran for a day on 2026-12-02, leaving 14 orphaned workers that starved
# the box and produced BrokenProcessPool failures for unrelated scrapers. The
# cycle lock in app/scheduler/jobs.py stops new cycles from stacking, but it
# cannot reach processes started before it existed. Run this before a kick, or
# on its own with no arguments. Workers whose parent is still alive (the API's
# scheduler pool) are left alone.
set +e

killed_parents=0
for pid in $(pgrep -f "from app.scheduler.jobs import run_all_scrapers"); do
  echo "killing stale cycle parent $pid"
  kill "$pid" 2>/dev/null && killed_parents=$((killed_parents + 1))
done
if [ "$killed_parents" -gt 0 ]; then
  sleep 2
fi

killed_workers=0
for pid in $(pgrep -f "multiprocessing.spawn"); do
  parent=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
  if [ -z "$parent" ] || [ "$parent" = "1" ]; then
    echo "killing orphaned pool worker $pid"
    kill "$pid" 2>/dev/null && killed_workers=$((killed_workers + 1))
  fi
done

echo "cleanup: $killed_parents stale parent(s), $killed_workers orphaned worker(s)"
