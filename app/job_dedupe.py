"""Keys that tell two stored rows apart as the same posting (newest jobs view).

Kept free of database and web imports so it can be tested anywhere.
"""
import re
from typing import Optional, Tuple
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


def dupe_keys(url: Optional[str], company: Optional[str], title: Optional[str],
              location: Optional[str]) -> Tuple[Optional[str], Tuple[str, str, str]]:
    """(link key or None, (company, title, location)) for one row."""
    return url_key(url), (_company(company), _norm(title), _norm(location))
