"""
Newest DS / ML / AI Jobs page.

Built for applying early: jobs are picked by title family (app/role_families.py)
and sorted by when they were posted, never by resume match score. Rows first
seen since your previous visit carry a NEW tag, and one click switches the
list to only those.
"""
import logging
import time
import traceback

import pandas as pd
import streamlit as st

from app.dashboard.auth import get_current_user, is_authenticated
from dashboard_components.custom_jobs_table import (
    SORT_FIRST_SEEN,
    SORT_POSTED,
    display_custom_jobs_table,
)
from dashboard_components.filters import signal_filter_sidebar, signal_summary
from dashboard_components.last_visit import mark_all_seen, session_baseline
from dashboard_components.utils import fetch_data, fetch_data_with_params, format_job_date

logger = logging.getLogger("job_tracker.dashboard.latest_jobs_page")

FALLBACK_FAMILIES = ["Data Science", "Machine Learning", "AI Engineer", "MLOps",
                     "LLM / GenAI", "Data / Analytics"]
FALLBACK_DEFAULT = FALLBACK_FAMILIES[:5]

WINDOWS = {"24h": 24, "3 days": 72, "7 days": 168, "14 days": 336}
DEFAULT_WINDOW = "3 days"
SHOW_ALL = "Everything in window"
SHOW_NEW = "New since last visit"
SORTS = {"Posted date (newest)": SORT_POSTED, "First seen by tracker": SORT_FIRST_SEEN}


CHANGEDETECTION = "changedetection"
DISCOVERY_CHOICES = {"All sources": None, "Public boards (NEW SRC)": "ats_sweep",
                     "Hacker News (HN)": "hn", "Workable search (WK)": "workable",
                     "Daily feed (FEED)": "open_feed"}


def build_params(hours, families, sort, companies=(), search="", since=None, signal_params=(),
                 source=None):
    """Query parameters for /jobs/latest as (name, value) pairs."""
    params = [("hours", hours), ("sort", sort)]
    params += [("family", f) for f in families]
    params += [("company", c) for c in companies]
    if search:
        params.append(("search", search))
    if since is not None:
        params.append(("since", since.strftime("%Y-%m-%dT%H:%M:%S")))
    params += list(signal_params)
    if source:
        params.append(("source", source))
    return params


def _user_key():
    if is_authenticated():
        user = get_current_user() or {}
        if user.get("email"):
            return user["email"]
    return "anonymous"


def display_latest_jobs_page():
    page_start = time.time()
    st.title("Newest DS / ML / AI Jobs")
    st.caption(
        "Sorted by posting date, ignoring resume match scores. Jobs are picked by "
        "**title** family. Boards publish a posting *date*; **First seen** is when "
        "this tracker found the job (scraped 4x every weekday)."
    )

    user_key = _user_key()
    baseline = session_baseline(st.session_state, user_key)

    # -- Main controls: the few choices that matter most ----------------------
    col_window, col_show, col_sort = st.columns([2, 2, 2])
    with col_window:
        window_label = st.radio("Posted within", list(WINDOWS), horizontal=True,
                                index=list(WINDOWS).index(DEFAULT_WINDOW), key="latest_window")
    with col_show:
        show = st.radio("Show", [SHOW_ALL, SHOW_NEW], horizontal=True, key="latest_show")
    with col_sort:
        sort_label = st.radio("Sort by", list(SORTS), horizontal=True, key="latest_sort")

    family_data = fetch_data("jobs/latest/families") or {}
    all_families = family_data.get("families") or FALLBACK_FAMILIES
    default_families = family_data.get("default_families") or FALLBACK_DEFAULT
    families = st.multiselect("Role family", all_families, default=default_families,
                              key="latest_families")
    if not families:
        st.info("Pick at least one role family.")
        return

    # -- Sidebar: secondary filters ----------------------------------------
    st.sidebar.header("Filters")
    signal_params = signal_filter_sidebar(
        "latest", default_location="US + unclear (multi-location, remote, N/A)"
    )
    st.sidebar.subheader("Company & keyword")
    companies = sorted((fetch_data("jobs/companies") or {}).get("companies", []))
    selected_companies = st.sidebar.multiselect("Companies", companies, default=[],
                                                key="latest_companies")
    search = st.sidebar.text_input("Search title or description", key="latest_search")
    st.sidebar.subheader("Found by")
    only_changedetection = st.sidebar.checkbox(
        "Only change detection finds", key="latest_only_changedetection",
        help=("Jobs that changedetection.io saw on Workday career sites the tracker "
              "couldn't scrape. They carry a CD tag in the list."),
    )
    only_discovery = st.sidebar.selectbox(
        "Only new-source finds", list(DISCOVERY_CHOICES), index=0, key="latest_only_discovery",
        help=("Jobs from public boards no scraper reads (NEW SRC), Hacker News (HN) "
              "or Workable search (WK)."),
    )

    since = baseline if show == SHOW_NEW else None
    if show == SHOW_NEW and baseline is None:
        st.info("This is your first visit on this browser account, so everything counts as new.")

    params = build_params(WINDOWS[window_label], families, SORTS[sort_label],
                          selected_companies, search, since, signal_params,
                          source=(CHANGEDETECTION if only_changedetection
                                  else DISCOVERY_CHOICES[only_discovery]))
    data = fetch_data_with_params("jobs/latest", params, timeout=60)
    if data is None:
        st.error("Could not load jobs from the API.")
        return
    jobs = data.get("jobs", [])

    head_left, head_right = st.columns([4, 1])
    with head_left:
        label = "new since last visit" if since else f"posted in the last {window_label}"
        st.subheader(f"{data.get('total', len(jobs))} jobs · {label}")
        if baseline:
            st.caption(f"Last visit: {format_job_date(baseline.strftime('%Y-%m-%d %H:%M:%S'))}")
        counts = data.get("source_counts") or {}
        found = counts.get(CHANGEDETECTION, 0)
        if found and not only_changedetection:
            st.caption(f"{found} of these were found by change detection (tagged CD).")
        extra = {label: counts.get(src, 0) for label, src in DISCOVERY_CHOICES.items() if src}
        if any(extra.values()) and not DISCOVERY_CHOICES[only_discovery]:
            st.caption("From new sources: " + ", ".join(f"{n} {label}" for label, n in extra.items() if n) + ".")
    with head_right:
        if st.button("Mark all as seen", key="latest_mark_seen",
                     help="Start the NEW tags and the 'new since last visit' view from now."):
            mark_all_seen(st.session_state, user_key)
            st.rerun()

    if not jobs:
        st.info("No jobs for these filters. Try a longer window or more role families.")
        return

    try:
        df = pd.DataFrame(jobs)
        summary = signal_summary(df)
        if summary:
            st.caption(summary)
        counts = data.get("family_counts", {})
        metric_cols = st.columns(len(families))
        for col, name in zip(metric_cols, families):
            col.metric(name, int(counts.get(name, 0)))
        display_custom_jobs_table(df, sort_by=SORTS[sort_label], show_first_seen=True,
                                  new_since=baseline, header=None)
    except Exception as exc:
        st.error(f"Error showing jobs: {exc}")
        logger.error("Error showing latest jobs: %s\n%s", exc, traceback.format_exc())

    st.sidebar.write("---")
    st.sidebar.caption(f"Page loaded in {time.time() - page_start:.2f}s")
