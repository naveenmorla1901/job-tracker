"""Sidebar filters shared by the job pages: location, visa sponsorship, level.

The API tags every job (see app/job_signals.py); these widgets only choose
which tags to keep and turn the choice into request parameters.
"""
import streamlit as st

LOCATION_OPTIONS = {
    "US only": "us",
    "US + unclear (multi-location, remote, N/A)": "us_unclear",
    "Anywhere": "any",
}
SPONSORSHIP_OPTIONS = {
    "Any": "any",
    "Sponsorship included": "included",
    "Hide 'no sponsorship' jobs": "hide_ruled_out",
}
LEVELS = ["Intern", "Entry / Mid", "Senior", "Lead / Staff", "Manager+"]


def signal_filter_sidebar(key_prefix, default_location="US only",
                          default_sponsorship="Any", default_levels=None):
    """Render the shared filters and return API params as (name, value) pairs."""
    st.sidebar.subheader("Location & visa")
    location_label = st.sidebar.radio(
        "Location",
        list(LOCATION_OPTIONS),
        index=list(LOCATION_OPTIONS).index(default_location),
        key=f"{key_prefix}_location_scope",
        help=(
            "Jobs outside the US are always hidden unless you pick Anywhere. "
            "'Unclear' covers postings whose location can't be pinned down, "
            "such as '3 Locations', 'Remote' or 'N/A'."
        ),
    )
    sponsorship_label = st.sidebar.selectbox(
        "Visa sponsorship",
        list(SPONSORSHIP_OPTIONS),
        index=list(SPONSORSHIP_OPTIONS).index(default_sponsorship),
        key=f"{key_prefix}_sponsorship",
        help=(
            "Read from the job description by keyword. 'Included' means the "
            "posting says it sponsors visas (H-1B, visa sponsorship available, "
            "...). A posting that says nothing counts as Not included."
        ),
    )
    levels = st.sidebar.multiselect(
        "Level",
        LEVELS,
        default=default_levels if default_levels is not None else LEVELS,
        key=f"{key_prefix}_levels",
        help="Taken from the title: intern, senior, lead/staff/principal, manager/director/VP.",
    )

    params = [
        ("location_scope", LOCATION_OPTIONS[location_label]),
        ("sponsorship", SPONSORSHIP_OPTIONS[sponsorship_label]),
    ]
    # All levels selected (or none) means no level filter.
    if levels and set(levels) != set(LEVELS):
        params += [("level", level) for level in levels]
    return params


def signal_summary(df):
    """Short counts line for the tags on the current result set."""
    if df.empty:
        return ""
    parts = []
    if "region" in df.columns:
        unclear = int((df["region"] == "unclear").sum())
        if unclear:
            parts.append(f"{unclear} with unclear location")
    if "sponsorship" in df.columns:
        included = int((df["sponsorship"] == "included").sum())
        parts.append(f"{included} mention visa sponsorship")
    return " · ".join(parts)
