"""South Park Commons (San Francisco / New York / Bengaluru), a founder community
with a pre-seed fund (the SPC Founder Fellowship) that invests "from pre-idea
to seed stage and beyond".

About 200 companies, each with industry, founding year, city and a "status"
that is mostly the company's funding stage (Pre-seed, Seed, Series A/B,
Growth, Unicorn) and otherwise "Acquired". Only Acquired (and Public/IPO,
should it appear) becomes an outcome; a funding stage says nothing about
whether the company still operates. The website comes from each company's
page on the site (for acquired companies only when it shares a token with the
name, since it often points at the acquirer).

Endpoints:
* https://www.southparkcommons.com/companies/ : an Astro page that embeds every
  company as JSON in ``<script type="application/json" id="company-data">``.
* https://www.southparkcommons.com/companies/<slug>/ : one page per company
  (~200 requests, 2 s apart; an interrupted fetch resumes) for its "Website"
  link.

robots.txt allows everything. The terms of service
(https://www.southparkcommons.com/terms-of-service) say nothing about
automated access.
"""

from __future__ import annotations

import html
import json
import re
import time

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "southparkcommons"
META = {
    "name": "South Park Commons companies",
    "url": "https://www.southparkcommons.com/companies/",
    "license": "No explicit license; public portfolio page "
               "(see https://www.southparkcommons.com/terms-of-service)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_BASE = "https://www.southparkcommons.com/companies/"
_RAW = pf.RAW_DIR / SOURCE
_PAUSE = 2.0
FIRM_KEY = "south-park-commons"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "South Park Commons", "country": "USA",
    "city": "San Francisco", "website": "https://www.southparkcommons.com",
    "type_hint": "vc", "ids": {"domain": "southparkcommons.com"},
}
_OUTCOME = {"acquired": "acquired", "ipo": "ipo", "public": "ipo",
            "closed": "closed", "shut down": "closed", "inactive": "closed"}
# The site gives a city only. These are unambiguous; others get no country.
_CITY_COUNTRY = {
    "san francisco": "USA", "new york": "USA", "los angeles": "USA", "denver": "USA",
    "miami": "USA", "boston": "USA", "seattle": "USA", "austin": "USA",
    "palo alto": "USA", "chicago": "USA", "bengaluru": "IND", "bangalore": "IND",
    "london": "GBR", "toronto": "CAN",
}


def _save(path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def _get(url: str, tries: int = 3) -> bytes:
    """pf.get, retrying dropped connections (http.request only retries URLError)."""
    for attempt in range(tries):
        try:
            return pf.get(url, pause=_PAUSE)
        except (ConnectionError, TimeoutError):
            if attempt == tries - 1:
                raise
            time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def _companies(page: str) -> list[dict]:
    m = re.search(r'<script type="application/json" id="company-data">(.*?)</script>', page, re.S)
    if not m:
        raise RuntimeError("SPC companies page has no company-data JSON; layout changed?")
    return json.loads(m.group(1))


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = _get(_BASE)
    companies = _companies(body.decode("utf-8", "replace"))
    _save(_RAW / "companies.html", body)
    for c in companies:
        slug = c.get("slug") or ""
        if not re.fullmatch(r"[A-Za-z0-9._-]+", slug):
            continue
        dest = _RAW / "detail" / f"{slug}.html"
        if dest.exists() and not refresh:
            continue  # resume an interrupted fetch
        _save(dest, _get(f"{_BASE}{slug}/"))
    pf.mark_fetched(SOURCE, endpoint=_BASE, detail=_BASE + "<slug>/")


def _website(slug: str) -> str | None:
    p = _RAW / "detail" / f"{slug}.html"
    if not p.exists():
        return None
    page = p.read_text(encoding="utf-8", errors="replace")
    for href, label in re.findall(r'<a [^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        if _text(label).lower() == "website":
            return html.unescape(href)
    return None


# Words too generic to tie a company name to a domain.
_GENERIC = {
    "the", "and", "inc", "labs", "lab", "tech", "technology", "technologies", "health",
    "healthcare", "security", "systems", "system", "software", "solutions", "group",
    "global", "network", "networks", "data", "apps", "care", "company", "therapeutics",
    "medical", "energy", "robotics", "digital", "media", "studio", "studios", "games",
    "capital", "financial", "finance", "cloud", "mobile", "online", "services",
    "partners", "ventures", "analytics", "insights", "platform",
}


def _own_domain(name: str, dom: str | None) -> bool:
    """False when the website shares nothing with the company name: for an
    acquired company that is usually the acquirer's site (e.g. ibm.com)."""
    if not dom:
        return False
    host = re.sub(r"[^a-z0-9]", "", ".".join(dom.split(".")[:-1]))
    flat = re.sub(r"[^a-z0-9]", "", name.lower())
    if not host or not flat:
        return False
    if flat in host or (len(host) >= 4 and host in flat):
        return True
    return any(t in host for t in re.findall(r"[a-z0-9]+", name.lower())
               if len(t) >= 4 and t not in _GENERIC)


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def parse() -> dict[str, int]:
    companies = _companies((_RAW / "companies.html").read_text(encoding="utf-8", errors="replace"))
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for c in companies:
            key, name, slug = c.get("id"), (c.get("name") or "").strip(), c.get("slug") or ""
            if not key or not name or key in seen:
                continue
            seen.add(key)
            dom = domain(_website(slug)) if slug else None
            label = (c.get("status") or "").strip()
            status = _OUTCOME.get(label.lower())
            if status == "acquired" and not _own_domain(name, dom):
                dom = None  # an acquired company's link may point at its acquirer
            city = (c.get("location") or "").strip()
            if city.lower() in ("", "other", "remote"):
                city = ""
            founded = c.get("founded") or ""
            year = int(founded) if founded.isdigit() and 1900 <= int(founded) <= 2100 else None
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": _CITY_COUNTRY.get(city.lower()), "city": city or None,
                "category": (c.get("industry") or "").strip() or None, "founded": year,
                "ids": {"domain": dom} if dom else None,
            })
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
            if status:
                w.write({
                    "kind": "outcome", "company_key": key, "status": status, "as_of": as_of,
                    "basis": "reported", "detail": label,
                    "url": f"{_BASE}{slug}/" if slug else None,
                })
        return w.counts
