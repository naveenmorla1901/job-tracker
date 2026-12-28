"""Keys that tell two stored rows apart as the same posting (newest jobs view).

Kept free of database and web imports so it can be tested anywhere.
"""
import re
from typing import Optional
from urllib.parse import urlsplit

_GREENHOUSE_HOSTS = ("job-boards.greenhouse.io", "boards.greenhouse.io")


def url_key(url: Optional[str]) -> Optional[str]:
    """A link without its query, fragment, trailing slash and host spelling."""
    text = (url or "").strip()
    if not text.lower().startswith(("http://", "https://")):
        return None
    parts = urlsplit(text)
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host in _GREENHOUSE_HOSTS:
        host = "boards.greenhouse.io"
    path = parts.path.rstrip("/").lower()
    if not path:
        return None
    return host + path


def _norm(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _company(text: Optional[str]) -> str:
    name = _norm(text)
    return re.sub(r"[,.]?\s+(inc|llc|ltd|corp|corporation|co)\.?$", "", name)


# Places too vague to tell two postings apart.
_VAGUE_PLACE_RE = re.compile(
    r"^(n/?a|none|null|-|remote|hybrid|on-?site|united states|usa|us|anywhere|"
    r"multiple locations|various|\d+ locations?)?$", re.I)


def dupe_keys(url: Optional[str], company: Optional[str], title: Optional[str],
              location: Optional[str], posted=None):
    """(link key or None, (company, title, place, day) or None) for one row.

    A company often has several openings with one title in one city (one per
    team), so the second key also needs the same posting day, and it is None
    when the place is missing or too vague to compare.
    """
    place = _norm(location)
    day = posted.date() if hasattr(posted, "date") else posted
    posting = None
    if not _VAGUE_PLACE_RE.match(place) and day is not None:
        posting = (_company(company), _norm(title), place, day)
    return url_key(url), posting
