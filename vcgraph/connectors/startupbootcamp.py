"""Startupbootcamp (Amsterdam), a network of industry-specific accelerators
(FinTech Amsterdam, Commerce Amsterdam, FashionTech Milan, Afritech, Digital
Health Berlin, InsurTech Hartford, ...).

About 540 portfolio companies, each with the accelerator program it joined
and the company's country. The listing has no websites, years or status, so
this source yields no outcomes; the program name is kept as the
investment's ``round_key``. (Websites sit on ~800 per-company pages, too many
to fetch politely.)

Endpoint: https://startupbootcamp.org/startups/portfolio-companies , a
Webflow page rendering every company as an ``alumnicard`` link to
``/startup/<slug>`` (one request). robots.txt only names sitemaps; the site
publishes a privacy policy but no terms of use.
"""

from __future__ import annotations

import html
import re

from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "startupbootcamp"
META = {
    "name": "Startupbootcamp portfolio companies",
    "url": "https://startupbootcamp.org/startups/portfolio-companies",
    "license": "No explicit license; public portfolio page (startupbootcamp.org publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://startupbootcamp.org/startups/portfolio-companies"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "startupbootcamp"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Startupbootcamp", "country": "NLD",
    "city": "Amsterdam", "website": "https://startupbootcamp.org", "type_hint": "accelerator",
    "ids": {"domain": "startupbootcamp.org"},
}
_FIXES = {"united kingom": "United Kingdom", "azerbijzan": "Azerbaijan"}


def fetch(refresh: bool = False) -> None:
    page = _RAW / "portfolio.html"
    if page.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = pf.get(_URL)
    if b"alumnicard" not in body:
        raise RuntimeError("Startupbootcamp portfolio page has no company cards; layout changed?")
    pf.raw_dir(SOURCE)
    tmp = page.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(page)
    pf.mark_fetched(SOURCE, endpoint=_URL)


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def _country(value: str) -> str | None:
    value = _FIXES.get(value.lower(), value)
    return pf.country(value) or pf.split_location(value)[1]


def parse() -> dict[str, int]:
    page = (_RAW / "portfolio.html").read_text(encoding="utf-8", errors="replace")
    companies: dict[str, dict] = {}
    programs: dict[str, list[str]] = {}
    for slug, card in re.findall(r'<a [^>]*href="/startup/([^"/?#]+)" class="alumnicard[^"]*">(.*?)</a>',
                                 page, re.S):
        tags: dict[str, list[str]] = {}
        for cls, val in re.findall(r'<h6 class="([^"]*)">(.*?)</h6>', card, re.S):
            tags.setdefault(cls, []).append(_text(val))
        name = _text((re.search(r'<h5 class="program-name">(.*?)</h5>', card, re.S) or [None, ""])[1])
        if not name:
            continue
        loc = (tags.get("tag-visible company-location") or [""])[0]
        if slug not in companies:
            companies[slug] = {"kind": "company", "key": slug, "name": name,
                               "country": _country(loc) if loc else None}
        for p in tags.get("tag-visible accelerator") or []:
            if p and p not in programs.setdefault(slug, []):
                programs[slug].append(p)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        for slug, rec in companies.items():
            w.write(rec)
            for p in programs.get(slug) or [None]:
                w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                         "round_type": "accelerator", "round_key": p})
        return w.counts
