"""
Outreach pack for a newly found posting: who to reach and a short note to send.

Nothing here sends a message. LinkedIn does not allow automated connection
requests or messages, so the pack is links and drafts for the person to use:

* LinkedIn people searches for the recruiter, the hiring manager and team
  peers at the company (``people_search_urls``)
* two connection notes under the configured character limit, one for a
  recruiter and one for a hiring manager or peer (``draft_notes``)
* a short email draft for when a contact's address is known (``draft_email``)
* an optional hand-off to a Clay webhook table that finds named contacts
  (``send_to_clay``); Clay writes its results wherever the table is set up to.

Personal details (name, one-line pitch) come from settings
(``OUTREACH_NAME``, ``OUTREACH_PITCH``), never from this repository.
"""
import logging
import re
from typing import Dict, List, Optional
from urllib.parse import urlencode

import requests

logger = logging.getLogger("job_tracker.outreach")

DEFAULT_NOTE_LIMIT = 290
NAME_PLACEHOLDER = "{first}"
# Length budget for the first name that replaces the placeholder.
NAME_ALLOWANCE = 10
HTTP_TIMEOUT = 20

_SENIORITY_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|director|head|manager|vp)\b", re.I
)
_REQ_SUFFIX_RE = re.compile(r"\s*[\(\[\-–—|,]\s*(?:req|r|jr|job)?[\s\-#:]*\d{4,}.*$", re.I)


def short_title(title: str) -> str:
    """Posting title without trailing req numbers, team codes or location tails."""
    title = (title or "").strip()
    title = _REQ_SUFFIX_RE.sub("", title)
    title = re.split(r"\s+[-–—|]\s+", title)[0]
    return re.sub(r"\s+", " ", title).strip() or "open"


def _team_keywords(title: str) -> str:
    lowered = (title or "").lower()
    if "machine learning" in lowered or re.search(r"\bml\b", lowered):
        return "machine learning"
    if re.search(r"\b(ai|llm|genai|generative)\b", lowered):
        return "AI"
    if "data scien" in lowered:
        return "data science"
    if "mlops" in lowered:
        return "MLOps"
    return "data science"


def people_search_urls(company: str, title: str) -> Dict[str, str]:
    """LinkedIn people searches; the person opens them and picks who to contact."""
    team = _team_keywords(title)
    queries = {
        "recruiter": f'{company} technical recruiter',
        "hiring_manager": f'{company} {team} manager',
        "peers": f'{company} {short_title(title)}',
    }
    base = "https://www.linkedin.com/search/results/people/?"
    return {
        role: base + urlencode({"keywords": query, "origin": "GLOBAL_SEARCH_HEADER"})
        for role, query in queries.items()
    }


def _fit(text: str, limit: int) -> str:
    """Trim whole sentences until the note fits, counting a typical first name."""
    def length(value: str) -> int:
        return len(value.replace(NAME_PLACEHOLDER, "x" * NAME_ALLOWANCE))

    if length(text) <= limit:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    # Keep the greeting and the sign-off; drop middle sentences from the end.
    head, middle, tail = sentences[:1], sentences[1:-1], sentences[-1:]
    while middle and length(" ".join(head + middle + tail)) > limit:
        middle.pop()
    text = " ".join(head + middle + tail)
    if length(text) > limit:
        budget = limit - (length(text) - len(text))
        text = text[: max(0, budget - 1)].rstrip() + "…"
    return text


def draft_notes(company: str, title: str, name: str = "", pitch: str = "",
                limit: int = DEFAULT_NOTE_LIMIT) -> Dict[str, str]:
    """Two connection notes: one to a recruiter, one to a hiring manager or peer.

    Plain and warm, no tool lists and no numbers. ``{first}`` stays in the text
    for the person to replace with the contact's first name.
    """
    role = short_title(title)
    sign = f" Thanks, {name}" if name else " Thanks"
    me = f"I'm a {pitch}" if pitch else "My background is a close match"
    recruiter = (
        f"Hi {NAME_PLACEHOLDER}, I just applied for the {role} role at {company}. "
        f"{me}, and the work described is the kind I want to do next. "
        f"If you're handling this search, I'd be glad to share more or answer any questions."
        f"{sign}"
    )
    manager = (
        f"Hi {NAME_PLACEHOLDER}, I saw {company} is hiring a {role} and applied today. "
        f"{me}, and I'd love to learn what the team is working on and what would make "
        f"someone successful in the role. Open to a short chat?{sign}"
    )
    return {"recruiter": _fit(recruiter, limit), "hiring_manager": _fit(manager, limit)}


def draft_email(company: str, title: str, name: str = "", pitch: str = "") -> Dict[str, str]:
    """A short email to a recruiter or hiring manager, for when an address is known.

    Same rules as the notes: ``{first}`` stays for the contact's first name,
    and the person sends it themselves.
    """
    role = short_title(title)
    me = f"I'm a {pitch}" if pitch else "My background lines up closely with the role"
    body = (
        f"Hi {NAME_PLACEHOLDER},\n\n"
        f"I applied today for the {role} role at {company}. {me}, and the work in the posting "
        f"is the kind I want to do next.\n\n"
        f"If you're the right person for this search, I'd be glad to share more about my "
        f"recent work or set up a short call. If not, I'd be grateful for a pointer to whoever is.\n\n"
        f"{name or 'Thanks'}"
    )
    return {"subject": f"{role} application at {company}", "body": body}


def build_pack(job: dict, name: str = "", pitch: str = "",
               limit: int = DEFAULT_NOTE_LIMIT) -> dict:
    company = job.get("company") or ""
    title = job.get("job_title") or ""
    return {
        "searches": people_search_urls(company, title),
        "notes": draft_notes(company, title, name=name, pitch=pitch, limit=limit),
        "email": draft_email(company, title, name=name, pitch=pitch),
        "seniority": "senior" if _SENIORITY_RE.search(title) else "entry/mid",
    }


def sheet_row(job: dict, pack: dict) -> Dict[str, str]:
    """The fields the sheet connector's "outreach" action writes to the Outreach tab."""
    searches, notes, email = pack["searches"], pack["notes"], pack.get("email") or {}
    return {
        "company": job.get("company") or "",
        "title": job.get("job_title") or "",
        "url": job.get("job_url") or "",
        "recruiter_search": searches["recruiter"],
        "manager_search": searches["hiring_manager"],
        "team_search": searches["peers"],
        "note_recruiter": notes["recruiter"],
        "note_manager": notes["hiring_manager"],
        "email_subject": email.get("subject", ""),
        "email_body": email.get("body", ""),
    }


def format_pack(pack: dict) -> str:
    searches = pack["searches"]
    notes = pack["notes"]
    return (
        "Outreach (you send these yourself):\n"
        f"Recruiter search: {searches['recruiter']}\n"
        f"Hiring manager search: {searches['hiring_manager']}\n"
        f"Team search: {searches['peers']}\n"
        f"Note to recruiter: {notes['recruiter']}\n"
        f"Note to manager or peer: {notes['hiring_manager']}"
    )


def send_to_clay(job: dict, webhook_url: Optional[str], token: Optional[str] = None,
                 auth_header: str = "x-clay-webhook-auth") -> bool:
    """Post the job to a Clay webhook table. Returns True when Clay accepted it.

    Clay finds and enriches contacts inside the table; nothing is messaged.
    """
    if not webhook_url:
        return False
    payload = {
        "company": job.get("company"),
        "job_title": job.get("job_title"),
        "location": job.get("location"),
        "job_url": job.get("job_url"),
        "board": job.get("board"),
        "ats": job.get("ats"),
        "date_posted": job.get("date_posted"),
        "sponsorship": job.get("sponsorship"),
        "seniority": "senior" if _SENIORITY_RE.search(job.get("job_title") or "") else "entry/mid",
        # Clay can send its contacts back to the sheet's Outreach row with the
        # connector's "contacts" action, matched on this link.
        "sheet_match_url": job.get("job_url"),
    }
    headers = {auth_header: token} if token else {}
    try:
        response = requests.post(webhook_url, json=payload, headers=headers, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        return True
    except Exception as exc:
        logger.error("Clay hand-off failed for %s: %s", job.get("job_url"), exc)
        return False


__all__: List[str] = [
    "build_pack", "draft_email", "draft_notes", "sheet_row", "format_pack", "people_search_urls", "send_to_clay", "short_title",
]
