"""Keyword signals read from a posting: US location, visa sponsorship, level.

Everything here is plain keyword / regex matching so the API can tag every job
in a date window cheaply and the dashboard can filter on the result:

* ``classify_location`` -> "us", "non_us" or "unclear"
* ``detect_sponsorship`` -> "included", "not_included" (the posting rules it
  out) or "not_mentioned" (shown as "Not included" on the dashboard)
* ``classify_level`` -> "Intern", "Entry / Mid", "Senior", "Lead / Staff",
  "Manager+"
"""
from __future__ import annotations

import re
from typing import Iterable, Optional, Tuple

# ---------------------------------------------------------------------------
# Location
# ---------------------------------------------------------------------------
US = "us"
NON_US = "non_us"
UNCLEAR = "unclear"

REGION_LABELS = {US: "US", NON_US: "Outside US", UNCLEAR: "Unclear"}

# Location scopes accepted by the API and offered on the dashboard.
SCOPE_US = "us"                # only locations that name a US place
SCOPE_US_UNCLEAR = "us_unclear"  # plus "3 Locations", "Remote", "N/A", ...
SCOPE_ANY = "any"
LOCATION_SCOPES = (SCOPE_US, SCOPE_US_UNCLEAR, SCOPE_ANY)

US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC", "PR",
}
US_STATE_NAMES = (
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
    "south dakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "west virginia", "wisconsin", "wyoming", "puerto rico",
)
# Cities that boards often list without a state ("Palo Alto", "Hub - San
# Francisco"). Only names that are not also major cities abroad.
US_CITIES = (
    "san francisco", "bay area", "new york city", "nyc", "seattle", "palo alto",
    "mountain view", "menlo park", "sunnyvale", "cupertino", "santa clara",
    "san jose", "redwood city", "san mateo", "foster city", "south san francisco",
    "los angeles", "san diego", "el segundo", "irvine", "boston", "austin",
    "chicago", "atlanta", "dallas", "houston", "plano", "irving", "denver",
    "bellevue", "bentonville", "pittsburgh", "philadelphia", "jersey city",
    "miami", "tampa", "charlotte", "raleigh", "nashville", "phoenix",
    "minneapolis", "detroit", "salt lake city", "columbus", "cincinnati",
    "cleveland", "baltimore", "st. louis", "kansas city", "indianapolis",
    "milwaukee", "hartford", "richmond, va", "arlington, va",
)
US_PHRASES = (
    "united states", "usa", "u.s.a", "u.s.", "nationwide", "virtual us",
    "remote us", "us remote", "us-remote", "us - remote", "remote - us",
)

NON_US_COUNTRIES = (
    "canada", "mexico", "brazil", "argentina", "chile", "colombia", "peru",
    "uruguay", "ecuador", "venezuela", "costa rica", "guatemala", "panama",
    "united kingdom", "uk", "england", "scotland", "wales", "ireland",
    "germany", "deutschland", "france", "spain", "portugal", "italy",
    "netherlands", "belgium", "luxembourg", "switzerland", "austria", "sweden",
    "norway", "denmark", "finland", "iceland", "poland", "czech republic",
    "czechia", "slovakia", "hungary", "romania", "bulgaria", "serbia",
    "croatia", "slovenia", "greece", "cyprus", "malta", "estonia", "latvia",
    "lithuania", "ukraine", "belarus", "russia", "turkey", "türkiye",
    "turkiye", "azerbaijan", "armenia", "kazakhstan", "israel", "united arab emirates",
    "uae", "saudi arabia", "qatar", "bahrain", "kuwait", "oman", "jordan",
    "lebanon", "egypt", "morocco", "maroc", "tunisia", "nigeria", "kenya",
    "ghana", "ethiopia", "south africa", "india", "pakistan", "bangladesh",
    "sri lanka", "nepal", "singapore", "malaysia", "indonesia", "philippines",
    "vietnam", "thailand", "japan", "south korea", "korea", "china",
    "hong kong", "taiwan", "australia", "new zealand",
    # Regions used instead of a country on global boards.
    "emea", "apac", "latam", "europe", "european union", "asia", "middle east",
    "africa", "south america", "bundesweit", "eu",
)
# Cities and states abroad that boards list without a country. Names shared
# with US places (Dublin, Vancouver, Melbourne, Cambridge) are left out.
NON_US_PLACES = (
    "bengaluru", "bangalore", "hyderabad", "chennai", "mumbai", "pune",
    "gurugram", "gurgaon", "noida", "delhi", "kolkata", "ahmedabad",
    "karnataka", "karnātaka", "telangana", "telangāna", "maharashtra",
    "haryana", "tamil nadu", "tamil nādu", "uttar pradesh", "gujarat",
    "west bengal", "london", "manchester", "edinburgh", "paris", "berlin",
    "munich", "münchen", "stuttgart", "frankfurt", "hamburg", "amsterdam",
    "madrid", "barcelona", "lisbon", "lisboa", "warsaw", "warszawa", "krakow",
    "kraków", "katowice", "prague", "praha", "brno", "budapest", "bucharest",
    "cluj", "sofia", "bratislava", "zurich", "zürich", "geneva", "tel aviv",
    "herzliya", "toronto", "montreal", "montréal", "mississauga", "ottawa",
    "calgary", "ontario", "quebec", "québec", "british columbia", "alberta",
    "canadian", "tokyo", "seoul", "shanghai", "beijing", "shenzhen", "suzhou",
    "sydney", "manila", "taguig", "kuala lumpur", "penang", "mexico city",
    "ciudad de méxico", "guadalajara", "monterrey", "são paulo", "sao paulo",
    "bogota", "bogotá", "buenos aires", "santiago, chile", "casablanca",
    "dubai", "abu dhabi", "riyadh", "doha",
    # Added Dec 29, 2026: also read as "unclear".
    "kathmandu", "lalitpur", "pokhara", "tunis", "sfax",
    # Added Dec 27, 2026: seen as "unclear" and so shown in the US + unclear view.
    "zagreb", "auckland", "wellington", "cairo", "lagos", "abuja", "nairobi", "accra",
    "kigali", "cape town", "johannesburg", "belgrade", "novi sad", "kyiv", "kiev", "lviv",
    "kharkiv", "istanbul", "ankara", "taipei", "hanoi", "ho chi minh", "jakarta",
    "bangkok", "karachi", "lahore", "islamabad", "dhaka", "colombo", "medellín",
    "medellin", "cdmx", "cebu", "vilnius", "tallinn", "riga", "milan", "milano", "rome",
    "roma", "turin", "chandigarh", "kochi", "cochin", "jaipur", "indore", "coimbatore",
    "trivandrum", "thiruvananthapuram", "bhubaneswar", "tbilisi", "yerevan", "almaty",
    "montevideo", "lima, peru", "quito", "san josé, costa rica", "guatemala city",
    "brisbane", "perth, wa", "adelaide", "kraków", "wrocław", "wroclaw", "gdansk",
    "gdańsk", "poznan", "poznań", "lodz", "łódź", "porto", "valencia, spain", "seville",
    "dublin, ireland", "cork", "galway", "belfast", "glasgow", "bristol", "leeds",
    "birmingham, uk", "cambridge, uk", "oxford, uk", "copenhagen", "stockholm", "oslo",
    "helsinki", "vienna, austria", "brussels", "rotterdam", "the hague", "eindhoven",
    "athens, greece", "nicosia", "limassol", "sliema", "chisinau", "minsk",
)
# ISO-3 codes some boards append ("Toronto, ON, CAN"). Upper case only.
NON_US_ISO3 = {
    "IND", "CAN", "GBR", "ESP", "CHE", "SVK", "CRI", "POL", "CZE", "CHN",
    "CHL", "DEU", "FRA", "BRA", "MEX", "AUS", "JPN", "SGP", "ISR", "NLD",
    "IRL", "PHL", "MYS", "ARE", "ITA", "PRT", "SWE", "NOR", "DNK", "FIN",
    "BEL", "AUT", "HUN", "ROU", "BGR", "GRC", "TUR", "KOR", "TWN", "HKG",
    "VNM", "THA", "IDN", "ARG", "COL", "PER", "ZAF", "NZL", "EGY", "UKR",
}
CANADIAN_PROVINCE_CODES = {"ON", "BC", "QC", "AB", "NS", "MB", "SK", "NB", "NL", "PE"}


def _words_re(words: Iterable[str]) -> re.Pattern:
    alternatives = sorted({re.escape(w) for w in words}, key=len, reverse=True)
    return re.compile(
        r"(?<![a-z0-9])(?:" + "|".join(alternatives) + r")(?![a-z0-9])", re.I
    )


_US_PHRASE_RE = _words_re(US_PHRASES + US_STATE_NAMES)
_US_CITY_RE = _words_re(US_CITIES)
_US_TOKEN_RE = re.compile(r"(?<![A-Za-z])US(?![A-Za-z])")
_NON_US_RE = _words_re(NON_US_COUNTRIES + NON_US_PLACES)
_UPPER_TOKEN_RE = re.compile(r"(?<![A-Za-z])([A-Z]{2,3})(?![A-Za-z])")
# "Garching, DE, 85748", "Pune, MH, IN, 410501", "Spring, TX, US, 77389":
# a two-letter country code followed by a postal code.
_COUNTRY_POSTAL_RE = re.compile(r",\s*([A-Z]{2}),\s*\d[\d\s\-]*\s*$")
_STATE_SUFFIX_RE = re.compile(r"(?:,|-|\(|\s)\s*([A-Za-z]{2})\)?\s*$")
_PROVINCE_RE = re.compile(
    r",\s*(" + "|".join(sorted(CANADIAN_PROVINCE_CODES)) + r")(?![A-Za-z])"
)


# "Paris, TX", "London, KY": a US town that shares its name with a city
# abroad, written as "Town, ST". Two-letter codes that are also country codes
# boards use ("Hyderabad, IN", "Toronto, CA", "Berlin, DE") are left out.
_TOWN_STATE_RE = re.compile(r"^\s*([A-Za-zÀ-ÿ .'-]+),\s*([A-Z]{2})\s*$")
_STATE_CODES_ALSO_COUNTRIES = {"IN", "CA", "DE", "AR", "CO", "PA", "IL", "MA", "AL", "ID", "SC"}
_NON_US_COUNTRY_RE = _words_re(NON_US_COUNTRIES)
_PLACES_WITH_REGION = {p for p in NON_US_PLACES if "," in p}


def _us_town_with_state(raw: str) -> bool:
    match = _TOWN_STATE_RE.match(raw)
    if not match:
        return False
    code = match.group(2)
    if code not in US_STATE_CODES or code in _STATE_CODES_ALSO_COUNTRIES:
        return False
    if raw.strip().lower() in _PLACES_WITH_REGION:  # "Perth, WA" is Western Australia
        return False
    return not _NON_US_COUNTRY_RE.search(match.group(1))


def classify_location(location: Optional[str]) -> str:
    """Return "us", "non_us" or "unclear" for a board's location string.

    Strong US signals (country or state name, "US", a US postal suffix) win
    over non-US ones, so "San Francisco, CA; Toronto, Canada" stays US. A
    known US city or a bare state code on its own is a weak signal that a
    foreign place overrides: "Bangalore, KA, IN" is India, not Indiana, and
    "Hafeezpet Phoenix, Hyderabad" is India, not Arizona.
    "3 Locations", "Remote", "Hybrid" and "N/A" are unclear.
    """
    raw = (location or "").strip()
    if not raw:
        return UNCLEAR

    strong_us = bool(_US_PHRASE_RE.search(raw) or _US_TOKEN_RE.search(raw))
    non_us = bool(_NON_US_RE.search(raw) or _PROVINCE_RE.search(raw))

    postal = _COUNTRY_POSTAL_RE.search(raw)
    if postal:
        if postal.group(1) == "US":
            strong_us = True
        else:
            non_us = True

    us_city = bool(_US_CITY_RE.search(raw))
    state_code = False
    for token in _UPPER_TOKEN_RE.findall(raw):
        if token in NON_US_ISO3:
            non_us = True
        elif token in US_STATE_CODES:
            state_code = True
    if not state_code:
        # "Atlanta Ga", "Remote-fl" and other mixed-case state suffixes.
        suffix = _STATE_SUFFIX_RE.search(raw)
        state_code = bool(suffix and suffix.group(1).upper() in US_STATE_CODES)
    # "San Francisco, CA; Toronto, Canada": a US city with a state code is
    # as good as a country name.
    if us_city and state_code:
        strong_us = True
    weak_us = us_city or state_code

    if strong_us or _us_town_with_state(raw):
        return US
    if non_us:
        return NON_US
    if weak_us:
        return US
    return UNCLEAR


def location_in_scope(region: str, scope: str) -> bool:
    if scope == SCOPE_ANY:
        return True
    if scope == SCOPE_US:
        return region == US
    return region != NON_US


# ---------------------------------------------------------------------------
# Visa sponsorship
# ---------------------------------------------------------------------------
SPONSORSHIP_INCLUDED = "included"
SPONSORSHIP_NOT_INCLUDED = "not_included"   # the posting rules it out
SPONSORSHIP_NOT_MENTIONED = "not_mentioned"  # silent: treated as not included

SPONSORSHIP_LABELS = {
    SPONSORSHIP_INCLUDED: "Included",
    SPONSORSHIP_NOT_INCLUDED: "Not included",
    SPONSORSHIP_NOT_MENTIONED: "Not included",
}

# Sponsorship filters accepted by the API.
SPONSOR_ANY = "any"
SPONSOR_INCLUDED_ONLY = "included"
SPONSOR_HIDE_RULED_OUT = "hide_ruled_out"
SPONSORSHIP_FILTERS = (SPONSOR_ANY, SPONSOR_INCLUDED_ONLY, SPONSOR_HIDE_RULED_OUT)

_SPONSOR_HINT_RE = re.compile(
    r"sponsor|visa|h-?1b|immigration|citizen|green\s*card|clearance|"
    r"permanent\s+resident|work\s+authori",
    re.I,
)
# Split on sentence ends, but not inside "U.S." or "e.g.".
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[a-z0-9)\]][.!?])\s+|(?<=;)\s+|\n+|\s•\s")
_SPONSOR_WORD = r"(?:sponsor\w*|visas?|h-?1b|immigration\s+(?:support|assistance))"

_NEGATIVE_RES = [
    # "unable to sponsor", "will not provide visa sponsorship", "no H-1B".
    re.compile(
        r"\b(?:no|not|unable|cannot|can't|can\s+not|won't|will\s+not|does\s+not|"
        r"do\s+not|don't|doesn't|without|ineligible|isn't|is\s+not|are\s+not)\b"
        r"[^.;]{0,60}?" + _SPONSOR_WORD,
        re.I,
    ),
    # "sponsorship is not available", "visa sponsorship will not be provided".
    re.compile(
        _SPONSOR_WORD + r"[^.;]{0,40}?\b(?:not|unavailable|no\s+longer)\b",
        re.I,
    ),
    re.compile(r"\bmust\s+be\s+(?:a\s+)?(?:u\.?s\.?|united\s+states)\s+citizen", re.I),
    re.compile(r"\b(?:u\.?s\.?|united\s+states)\s+citizenship\s+(?:is\s+)?required", re.I),
    re.compile(r"\bcitizens?\s+only\b", re.I),
    re.compile(r"\b(?:active|current|secret|top\s+secret)\s+(?:security\s+)?clearance", re.I),
    re.compile(r"\bsecurity\s+clearance\s+(?:is\s+)?required", re.I),
    re.compile(r"\bts/sci\b", re.I),
    re.compile(r"\bgreen\s*card\s+(?:holders?\s+only|required)", re.I),
]
_POSITIVE_RES = [
    re.compile(
        r"\b(?:will|can|may|able\s+to|happy\s+to|willing\s+to|do|does|we)\s+"
        r"(?:\w+\s+){0,2}sponsor", re.I,
    ),
    re.compile(
        r"\b(?:visa|immigration|h-?1b)\s+sponsorship\s+(?:is\s+|may\s+be\s+)?"
        r"(?:available|provided|offered|supported|possible)", re.I,
    ),
    re.compile(r"\bsponsorship\s+(?:is\s+|may\s+be\s+)?(?:available|provided|offered)", re.I),
    re.compile(
        r"\b(?:offer|offers|provide|provides|support|supports|including)\s+"
        r"(?:\w+\s+){0,3}(?:visa|h-?1b|immigration)\s*(?:sponsorship|support|transfers?)?",
        re.I,
    ),
    re.compile(r"\beligible\s+for\s+(?:visa\s+|immigration\s+)?sponsorship", re.I),
    re.compile(r"\bh-?1b\s+(?:transfer|sponsorship)s?\b", re.I),
    re.compile(r"\b(?:stem\s+)?opt\s+(?:and|or|/)\s+(?:stem\s+opt|cpt|h-?1b)", re.I),
]


def detect_sponsorship(description: Optional[str]) -> Tuple[str, Optional[str]]:
    """Classify the visa-sponsorship language in a description.

    Returns ``(status, evidence)``. A posting that both offers and rules out
    sponsorship is treated as ruling it out. A posting that says nothing is
    "not_mentioned", which the dashboard shows as "Not included".
    """
    text = description or ""
    if not text or not _SPONSOR_HINT_RE.search(text):
        return SPONSORSHIP_NOT_MENTIONED, None

    positive: Optional[str] = None
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        if not _SPONSOR_HINT_RE.search(sentence):
            continue
        for pattern in _NEGATIVE_RES:
            match = pattern.search(sentence)
            if match:
                return SPONSORSHIP_NOT_INCLUDED, _evidence(sentence, match)
        if positive is None:
            for pattern in _POSITIVE_RES:
                match = pattern.search(sentence)
                if match:
                    positive = _evidence(sentence, match)
                    break

    if positive:
        return SPONSORSHIP_INCLUDED, positive
    return SPONSORSHIP_NOT_MENTIONED, None


def _evidence(sentence: str, match: re.Match) -> str:
    start = max(0, match.start() - 40)
    end = min(len(sentence), match.end() + 40)
    snippet = " ".join(sentence[start:end].split())
    return ("…" if start else "") + snippet + ("…" if end < len(sentence) else "")


def sponsorship_in_filter(status: str, wanted: str) -> bool:
    if wanted == SPONSOR_INCLUDED_ONLY:
        return status == SPONSORSHIP_INCLUDED
    if wanted == SPONSOR_HIDE_RULED_OUT:
        return status != SPONSORSHIP_NOT_INCLUDED
    return True


# ---------------------------------------------------------------------------
# Level
# ---------------------------------------------------------------------------
LEVELS = ["Intern", "Entry / Mid", "Senior", "Lead / Staff", "Manager+"]

_LEVEL_RES = [
    ("Intern", re.compile(
        r"\b(?:intern|internship|co-?op|apprentice|working\s+student|"
        r"werkstudent|praktikum|trainee)\b", re.I)),
    ("Manager+", re.compile(
        r"\b(?:manager|director|head\s+of|vice\s+president|vp|svp|evp|avp|"
        r"chief|cto|cdo|executive|president)\b", re.I)),
    ("Lead / Staff", re.compile(
        r"\b(?:lead|staff|principal|distinguished|architect|fellow)\b", re.I)),
    ("Senior", re.compile(r"\b(?:senior|sr\.?|iii|iv|expert)(?![a-z])", re.I)),
]


def classify_level(title: Optional[str]) -> str:
    """Coarse seniority bucket from the title alone."""
    text = title or ""
    for level, pattern in _LEVEL_RES:
        if pattern.search(text):
            return level
    return "Entry / Mid"


# ---------------------------------------------------------------------------
def job_signals(title: str, location: str, description: str) -> dict:
    """All tags for one job, ready to merge into an API job dict."""
    region = classify_location(location)
    sponsorship, evidence = detect_sponsorship(description)
    return {
        "region": region,
        "region_label": REGION_LABELS[region],
        "sponsorship": sponsorship,
        "sponsorship_label": SPONSORSHIP_LABELS[sponsorship],
        "sponsorship_evidence": evidence,
        "level": classify_level(title),
    }
