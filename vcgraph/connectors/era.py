"""ERA (Entrepreneurs Roundtable Accelerator), New York.

About 400 companies from ERA's cohorts since 2011, each with its cohort
(e.g. "Summer 2013"), category and usually a website. Companies that were
acquired carry an "acquired" badge on their card; ERA marks nothing else, so
only acquisitions become outcomes (no badge says nothing about the rest).

Endpoint: https://www.eranyc.com/companies/ (one HTML page, one
``<article class="companies-cell">`` per company). robots.txt only disallows
/wp-admin/; the site publishes no terms of use.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "era"
META = {
    "name": "ERA (Entrepreneurs Roundtable Accelerator) companies",
    "url": "https://www.eranyc.com/companies/",
    "license": "No explicit license; public portfolio page (no terms of use published)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://www.eranyc.com/companies/"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "era-nyc"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Entrepreneurs Roundtable Accelerator",
    "country": "USA", "city": "New York", "website": "https://www.eranyc.com",
    "type_hint": "accelerator", "founded": 2011, "ids": {"domain": "eranyc.com"},
}
# ERA's winter cohort starts in January, the summer one in June.
_SEASON_MONTH = {"winter": "01", "spring": "03", "summer": "06", "fall": "09"}
_SOCIAL = ("linkedin.com", "instagram.com", "twitter.com", "facebook.com", "x.com")


def fetch(refresh: bool = False) -> None:
    page = _RAW / "companies.html"
    if page.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = pf.get(_URL)
    if b"companies-cell" not in body:
        raise RuntimeError("ERA companies page has no company cells; layout changed?")
    pf.raw_dir(SOURCE)
    tmp = page.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(page)
    pf.mark_fetched(SOURCE, endpoint=_URL)


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def _cohort_date(program: str) -> str | None:
    m = re.search(r"(winter|spring|summer|fall)\s+(20\d\d)", program, re.I)
    if m:
        return f"{m.group(2)}-{_SEASON_MONTH[m.group(1).lower()]}"
    m = re.search(r"\b(20\d\d)\b", program)
    return m.group(1) if m else None


def parse() -> dict[str, int]:
    text = (_RAW / "companies.html").read_text(encoding="utf-8", errors="replace")
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for cell in re.findall(r'<article class="companies-cell.*?</article>', text, re.S):
            slug = re.search(r'data-company-slug="([^"]+)"', cell)
            name = _text((re.search(r'class="panel__headline">(.*?)</h2>', cell, re.S) or [None, None])[1])
            if not slug or not name or slug.group(1) in seen:
                continue
            key = slug.group(1)
            seen.add(key)
            category = _text((re.search(r'class="panel__category">(.*?)</span>', cell, re.S) or [None, None])[1])
            program = _text((re.search(r'class="panel__program">(.*?)</span>', cell, re.S) or [None, None])[1])
            website = None
            for href, label in re.findall(r'<a href="([^"]+)"[^>]*>([^<]*)</a>', cell):
                if label.strip().lower() == "website":
                    website = html.unescape(href)
                    break
            dom = domain(website)
            if dom and any(dom == s or dom.endswith("." + s) for s in _SOCIAL):
                dom = None
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "category": category or None, "ids": {"domain": dom} if dom else None,
            })
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                "date": _cohort_date(program), "round_type": "accelerator",
            })
            if "acquired-icon" in cell:
                w.write({
                    "kind": "outcome", "company_key": key, "status": "acquired",
                    "as_of": as_of, "basis": "reported", "detail": "ERA badge: acquired",
                    "url": _URL,
                })
        return w.counts
