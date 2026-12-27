"""
Jobs table with colour-coded Apply button that auto-tracks applications.
"""
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import html as html_lib
from dashboard_components.utils import format_job_date, format_posted_date
from app.dashboard.auth import is_authenticated, get_current_user
from app.db.database import get_db
from app.db.models import UserJob, Job, User
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)

# Short tag shown before a title, by raw_data["found_by"] (see app/job_sources.py).
SOURCE_TAGS = {
    "changedetection": ("CD", "Found by change detection on a career site the tracker could not scrape"),
    "ats_sweep": ("NEW SRC", "Found on a public job board no tracker scraper reads"),
    "hn": ("HN", "Found in Hacker News Who is hiring or a YC job post"),
    "workable": ("WK", "Found in Workable job search"),
    "open_feed": ("FEED", "Found in the free daily job-board feed (Paylocity, BambooHR)"),
}


def _get_user_by_email(db, email):
    return db.query(User).filter(User.email == email).first()


def get_tracked_jobs(user_email):
    """Return a set of job-id strings the user has already applied to."""
    try:
        db = next(get_db())
        user = _get_user_by_email(db, user_email)
        if not user:
            return set()
        rows = db.query(UserJob.job_id).filter(
            UserJob.user_id == user.id,
            UserJob.is_applied == True,  # noqa: E712
        ).all()
        return {str(r.job_id) for r in rows}
    except Exception as e:
        logger.error(f"Error getting tracked jobs: {e}")
        return set()


def mark_job_applied(user_email, job_id):
    """Upsert a UserJob row with is_applied=True."""
    try:
        db = next(get_db())
        user = _get_user_by_email(db, user_email)
        if not user:
            return False
        job = db.query(Job).filter(Job.id == job_id).first()
        if not job:
            return False

        user_job = db.query(UserJob).filter(
            UserJob.user_id == user.id,
            UserJob.job_id == job_id,
        ).first()

        if user_job:
            user_job.is_applied = True
            user_job.date_updated = datetime.now(timezone.utc)
        else:
            user_job = UserJob(
                user_id=user.id,
                job_id=job_id,
                is_applied=True,
                date_saved=datetime.now(timezone.utc),
            )
            db.add(user_job)

        db.commit()
        return True
    except Exception as e:
        logger.error(f"Error marking job applied: {e}")
        db.rollback()
        return False


SORT_POSTED = "posted"
SORT_FIRST_SEEN = "first_seen"


def sort_jobs(df_jobs, sort_by=None):
    """Order rows for the table.

    sort_by "posted": newest original posting date first (ties: newest first
    seen); "first_seen": newest to the tracker first. None keeps the legacy
    order (match score when present, else first seen). Never uses the score
    unless sort_by is None.
    """
    def _by(cols):
        cols = [c for c in cols if c in df_jobs.columns]
        return df_jobs.sort_values(by=cols, ascending=[False] * len(cols), kind="mergesort") if cols else df_jobs

    if sort_by == SORT_POSTED:
        return _by(["date_posted", "first_seen"])
    if sort_by == SORT_FIRST_SEEN:
        return _by(["first_seen", "date_posted"])
    if "match_score" in df_jobs.columns:
        return _by(["match_score", "first_seen"])
    if "first_seen" in df_jobs.columns:
        return _by(["first_seen"])
    return _by(["date_posted"])


def display_custom_jobs_table(df_jobs, sort_by=None, show_first_seen=False,
                              new_since=None, header="Job Listings"):
    """Render the jobs table.

    Logged-in users: clicking "Apply Now" opens the external URL *and*
    marks the job as applied in the DB.  Already-applied jobs show a
    green "Applied" button instead of blue.

    show_first_seen: "Posted" shows the board's posting date (relative and
    absolute) and a separate "First seen" column shows when the tracker found
    it. new_since (naive UTC datetime): rows first seen after it get a NEW tag.
    """

    user_email = None
    if is_authenticated():
        user = get_current_user()
        if user and "email" in user:
            user_email = user["email"]

    applied_ids: set = set()
    if user_email:
        applied_ids = get_tracked_jobs(user_email)

    # --- Handle incoming "mark applied" callback via query params ----------
    if user_email and "mark_applied" in st.query_params:
        job_id_str = st.query_params["mark_applied"]
        if job_id_str not in applied_ids:
            mark_job_applied(user_email, int(job_id_str))
            applied_ids.add(job_id_str)
        st.query_params.clear()

    if header:
        st.header(header)

    # --- Sort ---------------------------------------------------------------
    show_match = "match_score" in df_jobs.columns
    df_jobs = sort_jobs(df_jobs, sort_by)
    show_first_seen = show_first_seen and "first_seen" in df_jobs.columns and not show_match
    new_since_str = new_since.strftime("%Y-%m-%d %H:%M:%S") if new_since else None

    # --- Columns ---------------------------------------------------------------
    show_visa = "sponsorship" in df_jobs.columns
    # (header, width %, extra css) in display order
    columns = [("Job Title", 22 if show_match else 25, ""),
               ("Company", 13 if show_match else 16, ""),
               ("Location", 13 if show_match else 16, "")]
    if show_visa:
        columns.append(("Visa", 8, "text-align: center;"))
    if show_match:
        columns += [("Match", 6, "text-align: center;"), ("Matched Skills", 12, "")]
    if show_first_seen:
        columns = [("Job Title", 24, ""), ("Company", 13, ""), ("Location", 14, "")]
        if show_visa:
            columns.append(("Visa", 8, "text-align: center;"))
        columns += [("Posted", 12, "font-weight: bold;"),
                    ("First seen", 12, ""),
                    ("Job Type", 8, ""),
                    ("Apply", 9, "text-align: center;")]
    else:
        columns += [("Posted Date", 10 if show_match else 14, "font-weight: bold;"),
                    ("Job Type", 7 if show_match else 10, ""),
                    ("Apply", 9, "text-align: center;")]

    # --- Build HTML table rows ----------------------------------------------
    rows_html = ""
    for _, row in df_jobs.iterrows():
        job_id = str(row["id"])
        if show_first_seen:
            date_posted = html_lib.escape(format_posted_date(row["date_posted"]))
            first_seen = html_lib.escape(str(format_job_date(row["first_seen"])))
        else:
            date_posted = html_lib.escape(str(format_job_date(row.get("first_seen", row["date_posted"]))))
        job_url = html_lib.escape(row["job_url"].strip() if isinstance(row.get("job_url"), str) else "#")
        title = html_lib.escape(str(row["job_title"]))
        company = html_lib.escape(str(row["company"]))
        location_text = str(row["location"])
        location = html_lib.escape(location_text)
        region = row.get("region")
        if region == "unclear":
            location += " <span class='tag tag-unclear'>unclear</span>"
        elif region == "non_us":
            location += " <span class='tag tag-nonus'>outside US</span>"
        job_type = html_lib.escape(str(row.get("employment_type", "N/A")))
        already_applied = job_id in applied_ids

        title_cell = title
        source_tag = SOURCE_TAGS.get(row.get("found_by"))
        if source_tag:
            label, tip = source_tag
            title_cell = f"<span class='tag tag-cd' title='{tip}'>{label}</span> " + title_cell
        if new_since_str and str(row.get("first_seen") or "") > new_since_str:
            title_cell = "<span class='tag tag-new'>NEW</span> " + title_cell
        cells = [
            f"<td title='{title}'>{title_cell}</td>",
            f"<td>{company}</td>",
            f"<td title='{html_lib.escape(location_text)}'>{location}</td>",
        ]

        if show_visa:
            status = row.get("sponsorship")
            evidence = row.get("sponsorship_evidence")
            if status == "included":
                badge, label = "visa-yes", "Included"
                tip = evidence or "Description offers visa sponsorship"
            elif status == "not_included":
                badge, label = "visa-no", "Not included"
                tip = evidence or "Description rules out sponsorship"
            else:
                badge, label = "visa-none", "Not included"
                tip = "Sponsorship is not mentioned in the description"
            cells.append(
                f"<td style='text-align:center' title='{html_lib.escape(str(tip))}'>"
                f"<span class='tag {badge}'>{label}</span></td>"
            )

        if show_match:
            try:
                score = int(row.get("match_score") or 0)
            except (TypeError, ValueError):
                score = 0
            score_class = "score-high" if score >= 80 else "score-mid" if score >= 65 else "score-low"
            cells.append(
                f"<td style='text-align:center'>"
                f"<span class='score {score_class}'>{score}</span></td>"
            )
            skills = row.get("matched_skills") or []
            if isinstance(skills, str):
                skills = [part.strip() for part in skills.split(",") if part.strip()]
            skills_text = ", ".join(str(skill) for skill in skills[:4]) or "—"
            skills_full = ", ".join(str(skill) for skill in skills)
            cells.append(
                f"<td title='{html_lib.escape(skills_full)}'>"
                f"{html_lib.escape(skills_text)}</td>"
            )

        if user_email:
            if already_applied:
                btn = (
                    f"<a href='{job_url}' target='_blank' "
                    f"class='apply-btn apply-btn-done'>Applied</a>"
                )
            else:
                btn = (
                    f"<a href='{job_url}' target='_blank' "
                    f"class='apply-btn apply-btn-new' "
                    f"data-job-id='{job_id}'>Apply Now</a>"
                )
        else:
            btn = (
                f"<a href='{job_url}' target='_blank' "
                f"class='apply-btn apply-btn-new'>Apply Now</a>"
            )

        cells.append(f"<td>{date_posted}</td>")
        if show_first_seen:
            cells.append(f"<td>{first_seen}</td>")
        cells += [
            f"<td>{job_type}</td>",
            f"<td style='text-align:center'>{btn}</td>",
        ]
        rows_html += "<tr>" + "".join(cells) + "</tr>\n"

    num_rows = len(df_jobs)
    table_height = min(60 + num_rows * 42, 2000)

    column_css = "\n".join(
        f"th:nth-child({i}), td:nth-child({i}) {{ width: {width}%; {extra} }}"
        for i, (_, width, extra) in enumerate(columns, start=1)
    )
    header_html = "".join(f"<th>{name}</th>" for name, _, _ in columns)

    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: "Source Sans Pro", sans-serif; font-size: 0.9rem; color: #fafafa; background: transparent; }}
        table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
        th {{ background-color: #1E1E1E; color: white; text-align: left; padding: 8px;
              font-size: 0.9rem; font-weight: bold; border-bottom: 1px solid #444;
              position: sticky; top: 0; z-index: 2; }}
        td {{ padding: 8px; border-bottom: 1px solid #333; vertical-align: middle;
              overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        tr:hover {{ background-color: rgba(200, 200, 200, 0.1); }}

        {column_css}

        .score {{
            display: inline-block; min-width: 34px; padding: 2px 6px;
            border-radius: 10px; font-weight: bold; font-size: 0.78rem;
        }}
        .score-high {{ background-color: #1b5e20; color: #b9f6ca; }}
        .score-mid {{ background-color: #0d47a1; color: #bbdefb; }}
        .score-low {{ background-color: #37474f; color: #cfd8dc; }}

        .tag {{
            display: inline-block; padding: 1px 6px; border-radius: 8px;
            font-size: 0.7rem; font-weight: bold; vertical-align: middle;
        }}
        .tag-new {{ background-color: #e65100; color: #fff3e0; }}
        .tag-cd {{ background-color: #006064; color: #b2ebf2; }}
        .tag-unclear {{ background-color: #4e342e; color: #ffcc80; }}
        .tag-nonus {{ background-color: #4a148c; color: #e1bee7; }}
        .visa-yes {{ background-color: #1b5e20; color: #b9f6ca; }}
        .visa-no {{ background-color: #b71c1c; color: #ffcdd2; }}
        .visa-none {{ background-color: #37474f; color: #cfd8dc; }}

        .apply-btn {{
            display: inline-block; padding: 4px 10px;
            text-decoration: none; border-radius: 4px;
            font-size: 0.78rem; text-align: center;
            min-width: 80px; cursor: pointer; border: none;
            transition: background-color 0.3s;
        }}
        .apply-btn:hover {{ opacity: 0.85; }}
        .apply-btn-new {{ background-color: #1E90FF; color: white; }}
        .apply-btn-done {{ background-color: #4CAF50; color: white; }}
    </style>
    </head>
    <body>
    <table>
        <thead>
            <tr>
                {header_html}
            </tr>
        </thead>
        <tbody>
            {rows_html}
        </tbody>
    </table>
    <script>
        document.querySelectorAll('a.apply-btn-new[data-job-id]').forEach(function(btn) {{
            btn.addEventListener('click', function(e) {{
                var jobId = this.getAttribute('data-job-id');

                // Immediately flip the button to green "Applied"
                this.classList.remove('apply-btn-new');
                this.classList.add('apply-btn-done');
                this.textContent = 'Applied';
                this.removeAttribute('data-job-id');

                // Tell Streamlit (parent frame) to persist via query param
                try {{
                    var parentUrl = new URL(window.parent.location.href);
                    parentUrl.searchParams.set('mark_applied', jobId);
                    window.parent.location.href = parentUrl.toString();
                }} catch(err) {{
                    console.error('Could not notify parent:', err);
                }}
            }});
        }});
    </script>
    </body>
    </html>
    """

    components.html(full_html, height=table_height, scrolling=True)
