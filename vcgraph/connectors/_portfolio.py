"""Helpers shared by the portfolio-directory connectors (yc, techstars, ...).

Not a connector: the leading underscore keeps it out of ``all_connectors()``.

Conventions for portfolio connectors:

* ``fetch()`` saves raw API responses under ``data/raw/<SOURCE>/`` and calls
  :func:`mark_fetched` last, so ``parse()`` can run offline and knows the date
  the statuses were observed (the outcome ``as_of``).
* Every request goes through :func:`get`, which honours robots.txt and pauses
  between calls.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.robotparser
from pathlib import Path
from typing import Any

from ..http import request, user_agent
from ..normalize import iso3 as _code_to_iso3
from ..records import RAW_DIR


def raw_dir(source: str) -> Path:
    d = RAW_DIR / source
    d.mkdir(parents=True, exist_ok=True)
    return d


def mark_fetched(source: str, **info: Any) -> None:
    """Record when (and from where) the raw data was fetched. Call last in fetch()."""
    info = {"fetched": _dt.date.today().isoformat(), **info}
    (raw_dir(source) / "_fetched.json").write_text(json.dumps(info, indent=2))


def fetched_on(source: str) -> str:
    """Date (YYYY-MM-DD) the raw data was fetched; outcome ``as_of``."""
    p = RAW_DIR / source / "_fetched.json"
    if not p.exists():
        raise FileNotFoundError(f"no raw data for {source}; run `python -m vcgraph fetch {source}`")
    return json.loads(p.read_text())["fetched"]


def fetched_or_live(source: str) -> str:
    """For META["as_of"]: the fetch date if raw data exists, else "live"."""
    try:
        return fetched_on(source)
    except (FileNotFoundError, ValueError, KeyError):
        return "live"


def save_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.{threading.get_ident()}.part")  # writers never share one
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    tmp.replace(path)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def robots_allows(url: str) -> bool:
    """True unless the host's robots.txt disallows ``url`` for generic agents."""
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
        try:
            body = request(base + "/robots.txt", retries=1, timeout=30)
            rp.parse(body.decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                rp.parse(["User-agent: *", "Disallow: /"])  # busy or broken: read nothing this time
            else:
                rp = None  # no robots.txt: nothing disallowed
        except (urllib.error.URLError, TimeoutError, OSError):
            rp = None  # unreachable: the page fetch will fail on its own
        _robots[base] = rp
    rp = _robots[base]
    # Also honour rules aimed at user-directed AI agents: this tool is one.
    return rp is None or all(rp.can_fetch(ua, url) for ua in (user_agent(), *_AGENT_TOKENS))


_AGENT_TOKENS = ("Claude-User", "anthropic-ai")


def crawl_delay(url: str) -> float:
    """The host's robots.txt Crawl-delay for generic agents (0 if none)."""
    robots_allows(url)  # populates the cache
    p = urllib.parse.urlsplit(url)
    rp = _robots.get(f"{p.scheme}://{p.netloc}")
    try:
        return float(rp.crawl_delay(user_agent()) or 0) if rp else 0.0
    except (TypeError, ValueError):
        return 0.0


def get(url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None,
        pause: float = 1.0) -> bytes:
    """Polite GET/POST: refuses robots-disallowed URLs, then sleeps ``pause``
    seconds (or the host's Crawl-delay, if longer)."""
    if not robots_allows(url):
        raise PermissionError(f"robots.txt disallows {url}")
    try:
        return request(url, data=data, headers=headers)
    finally:
        time.sleep(max(pause, crawl_delay(url)))


def get_json(url: str, params: dict[str, Any] | None = None, *, body: Any = None,
             headers: dict[str, str] | None = None, pause: float = 1.0) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    data = None
    h = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    return json.loads(get(url, data=data, headers=h, pause=pause))


# --- countries --------------------------------------------------------------

_COUNTRY_NAMES = {
    "afghanistan": "AFG", "aland islands": "ALA", "albania": "ALB", "algeria": "DZA",
    "american samoa": "ASM", "andorra": "AND", "angola": "AGO", "anguilla": "AIA",
    "antigua and barbuda": "ATG", "argentina": "ARG", "armenia": "ARM", "aruba": "ABW",
    "australia": "AUS", "austria": "AUT", "azerbaijan": "AZE", "bahamas": "BHS",
    "the bahamas": "BHS", "bahrain": "BHR", "bangladesh": "BGD", "barbados": "BRB",
    "belarus": "BLR", "belgium": "BEL", "belize": "BLZ", "benin": "BEN", "bermuda": "BMU",
    "bhutan": "BTN", "bolivia": "BOL", "bosnia and herzegovina": "BIH",
    "bosnia & herzegovina": "BIH", "botswana": "BWA", "brazil": "BRA", "brasil": "BRA",
    "british virgin islands": "VGB", "brunei": "BRN", "brunei darussalam": "BRN",
    "bulgaria": "BGR", "burkina faso": "BFA", "burundi": "BDI", "cambodia": "KHM",
    "cameroon": "CMR", "canada": "CAN", "cape verde": "CPV", "cabo verde": "CPV",
    "cayman islands": "CYM", "central african republic": "CAF", "chad": "TCD",
    "chile": "CHL", "china": "CHN", "people's republic of china": "CHN", "prc": "CHN",
    "colombia": "COL", "comoros": "COM", "congo": "COG", "republic of the congo": "COG",
    "democratic republic of the congo": "COD", "dr congo": "COD", "drc": "COD",
    "costa rica": "CRI", "cote d'ivoire": "CIV", "côte d'ivoire": "CIV",
    "ivory coast": "CIV", "croatia": "HRV", "cuba": "CUB", "curacao": "CUW",
    "curaçao": "CUW", "cyprus": "CYP", "czech republic": "CZE", "czechia": "CZE",
    "denmark": "DNK", "djibouti": "DJI", "dominica": "DMA", "dominican republic": "DOM",
    "ecuador": "ECU", "egypt": "EGY", "el salvador": "SLV", "equatorial guinea": "GNQ",
    "eritrea": "ERI", "estonia": "EST", "eswatini": "SWZ", "swaziland": "SWZ",
    "ethiopia": "ETH", "faroe islands": "FRO", "fiji": "FJI", "finland": "FIN",
    "france": "FRA", "french polynesia": "PYF", "gabon": "GAB", "gambia": "GMB",
    "the gambia": "GMB", "georgia": "GEO", "germany": "DEU", "deutschland": "DEU",
    "ghana": "GHA", "gibraltar": "GIB", "greece": "GRC", "greenland": "GRL",
    "grenada": "GRD", "guam": "GUM", "guatemala": "GTM", "guernsey": "GGY",
    "guinea": "GIN", "guinea-bissau": "GNB", "guyana": "GUY", "haiti": "HTI",
    "honduras": "HND", "hong kong": "HKG", "hong kong sar": "HKG",
    "hong kong sar china": "HKG", "hungary": "HUN", "iceland": "ISL", "india": "IND",
    "indonesia": "IDN", "iran": "IRN", "iraq": "IRQ", "ireland": "IRL",
    "republic of ireland": "IRL", "isle of man": "IMN", "israel": "ISR", "italy": "ITA",
    "jamaica": "JAM", "japan": "JPN", "jersey": "JEY", "jordan": "JOR",
    "kazakhstan": "KAZ", "kenya": "KEN", "kiribati": "KIR", "kosovo": "XKX",
    "kuwait": "KWT", "kyrgyzstan": "KGZ", "laos": "LAO", "latvia": "LVA",
    "lebanon": "LBN", "lesotho": "LSO", "liberia": "LBR", "libya": "LBY",
    "liechtenstein": "LIE", "lithuania": "LTU", "luxembourg": "LUX", "macau": "MAC",
    "macao": "MAC", "madagascar": "MDG", "malawi": "MWI", "malaysia": "MYS",
    "maldives": "MDV", "mali": "MLI", "malta": "MLT", "marshall islands": "MHL",
    "mauritania": "MRT", "mauritius": "MUS", "mexico": "MEX", "méxico": "MEX",
    "micronesia": "FSM", "moldova": "MDA", "monaco": "MCO", "mongolia": "MNG",
    "montenegro": "MNE", "morocco": "MAR", "mozambique": "MOZ", "myanmar": "MMR",
    "burma": "MMR", "namibia": "NAM", "nepal": "NPL", "netherlands": "NLD",
    "the netherlands": "NLD", "holland": "NLD", "new caledonia": "NCL",
    "new zealand": "NZL", "nicaragua": "NIC", "niger": "NER", "nigeria": "NGA",
    "north korea": "PRK", "north macedonia": "MKD", "macedonia": "MKD", "norway": "NOR",
    "oman": "OMN", "pakistan": "PAK", "palau": "PLW", "palestine": "PSE",
    "palestinian territories": "PSE", "state of palestine": "PSE", "panama": "PAN",
    "papua new guinea": "PNG", "paraguay": "PRY", "peru": "PER", "philippines": "PHL",
    "the philippines": "PHL", "poland": "POL", "portugal": "PRT", "puerto rico": "PRI",
    "qatar": "QAT", "romania": "ROU", "russia": "RUS", "russian federation": "RUS",
    "rwanda": "RWA", "saint kitts and nevis": "KNA", "saint lucia": "LCA",
    "saint vincent and the grenadines": "VCT", "samoa": "WSM", "san marino": "SMR",
    "sao tome and principe": "STP", "saudi arabia": "SAU", "ksa": "SAU",
    "senegal": "SEN", "serbia": "SRB", "seychelles": "SYC", "sierra leone": "SLE",
    "singapore": "SGP", "sint maarten": "SXM", "slovakia": "SVK",
    "slovak republic": "SVK", "slovenia": "SVN", "solomon islands": "SLB",
    "somalia": "SOM", "somaliland": "SOM", "south africa": "ZAF", "south korea": "KOR",
    "korea": "KOR", "republic of korea": "KOR", "korea, republic of": "KOR",
    "south sudan": "SSD", "spain": "ESP", "españa": "ESP", "sri lanka": "LKA",
    "sudan": "SDN", "suriname": "SUR", "sweden": "SWE", "switzerland": "CHE",
    "syria": "SYR", "taiwan": "TWN", "tajikistan": "TJK", "tanzania": "TZA",
    "thailand": "THA", "timor-leste": "TLS", "east timor": "TLS", "togo": "TGO",
    "tonga": "TON", "trinidad and tobago": "TTO", "trinidad & tobago": "TTO",
    "tunisia": "TUN", "turkey": "TUR", "türkiye": "TUR", "turkiye": "TUR",
    "turkmenistan": "TKM", "turks and caicos islands": "TCA", "uganda": "UGA",
    "ukraine": "UKR", "united arab emirates": "ARE", "uae": "ARE",
    "united kingdom": "GBR", "uk": "GBR", "great britain": "GBR", "britain": "GBR",
    "england": "GBR", "scotland": "GBR", "wales": "GBR", "northern ireland": "GBR",
    "united states": "USA", "united states of america": "USA", "usa": "USA",
    "us": "USA", "u.s.": "USA", "u.s.a.": "USA", "america": "USA",
    "us virgin islands": "VIR", "uruguay": "URY", "uzbekistan": "UZB",
    "vanuatu": "VUT", "vatican city": "VAT", "venezuela": "VEN", "vietnam": "VNM",
    "viet nam": "VNM", "yemen": "YEM", "zambia": "ZMB", "zimbabwe": "ZWE",
}
_ISO3 = frozenset(_COUNTRY_NAMES.values())

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico",
}
_US_STATE_NAMES = {v.lower() for v in US_STATES.values()} - {"georgia"}


def country(value: str | None) -> str | None:
    """Country name, alpha-2 or alpha-3 code -> ISO alpha-3, else None."""
    if not value:
        return None
    v = " ".join(value.replace(" ", " ").split()).strip(" .,")
    if not v:
        return None
    hit = _COUNTRY_NAMES.get(v.lower())
    if hit:
        return hit
    if len(v) == 3 and v.upper() in _ISO3:
        return v.upper()
    if len(v) == 2:
        return _code_to_iso3(v)
    return None


def split_location(loc: str | None, *, us_states: bool = True) -> tuple[str | None, str | None]:
    """'San Francisco, CA, USA; Remote' -> ('San Francisco', 'USA').

    Uses the first ';'/'|'-separated location. The last comma part is the
    country; with ``us_states`` a trailing US state (code or name) means USA."""
    if not loc:
        return None, None
    first = loc.replace("|", ";").split(";")[0].strip()
    parts = [p.strip() for p in first.split(",") if p.strip()]
    if not parts:
        return None, None
    if parts[0].lower() in ("remote", "global", "worldwide", "unspecified", "n/a"):
        return None, None
    tail = parts[-1]
    iso = None
    if us_states and len(parts) > 1 and (tail.upper() in US_STATES or tail.lower() in _US_STATE_NAMES):
        iso = "USA"
    else:
        iso = country(tail)
    if len(parts) == 1:
        return (None, iso) if iso else (parts[0], None)
    return parts[0], iso
