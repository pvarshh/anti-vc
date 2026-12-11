"""Founders Fund portfolio, from https://foundersfund.com/portfolio/.

WordPress site; the portfolio is the ``company`` post type, read through
the REST API (``/wp-json/wp/v2/company?per_page=100``; ~64 companies, one
page). Each post has a slug, name, a "profiles" HTML snippet with the website
link (and sometimes a Crunchbase link, kept as a ``crunchbase`` id), founders
and an industry. There are no investment dates, stages or company statuses,
so the connector emits companies and investments only (no outcomes).

Terms: robots.txt allows everything and asks for ``Crawl-delay: 10``, which
is honoured. The site has no terms-of-use page (the footer mentions "Terms of
Use" without a link).
"""

from __future__ import annotations

import html
import re
import urllib.error
from typing import Any

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "foundersfund"
BASE = "https://foundersfund.com"
URL = BASE + "/portfolio/"
META = {
    "name": "Founders Fund portfolio",
    "url": URL,
    "license": "No explicit license; public portfolio page (no terms of use published)",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "foundersfund"
_RAW = RAW_DIR / SOURCE
_API = BASE + "/wp-json/wp/v2/company"
_PER_PAGE = 100
_CRAWL_DELAY = 10.0  # robots.txt Crawl-delay
_FIELDS = "id,slug,link,title,profiles,industry,founders"

_A = re.compile(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_CB = re.compile(r"crunchbase\.com/(?:organization|company)/([A-Za-z0-9_.-]+)", re.I)


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _RAW.glob("company-*.json"):
        old.unlink()
    page = 1
    while True:
        try:
            rows = P.get_json(_API, {"per_page": _PER_PAGE, "page": page, "_fields": _FIELDS},
                              pause=_CRAWL_DELAY)
        except urllib.error.HTTPError as e:
            if e.code == 400 and page > 1:  # WordPress: page number past the end
                break
            raise
        if not isinstance(rows, list):
            raise RuntimeError(f"{_API}: unexpected response {str(rows)[:200]}")
        P.save_json(_RAW / f"company-{page}.json", rows)
        if len(rows) < _PER_PAGE:
            break
        page += 1
    P.mark_fetched(SOURCE, endpoint=_API)


def _text(v: Any) -> str:
    if isinstance(v, dict):
        v = v.get("rendered")
    if not isinstance(v, str):
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", v)).split())


def _links(profiles: Any) -> tuple[str | None, str | None]:
    """(website URL, crunchbase id) from the 'profiles' HTML snippet."""
    website = cb = None
    for href, label in _A.findall(profiles if isinstance(profiles, str) else ""):
        href = html.unescape(href).strip()
        href = re.sub(r"^(https?:)/{3,}", r"\1//", href)  # 'http:///www.spacex.com/'
        m = _CB.search(href)
        if m:
            cb = cb or f"/organization/{m.group(1).lower()}"
        elif website is None and "website" in _text(label).lower():
            website = href
    return website, cb


def parse() -> dict[str, int]:
    rows: list[dict[str, Any]] = []
    for f in sorted(_RAW.glob("company-*.json"), key=lambda p: int(p.stem.split("-")[1])):
        rows.extend(P.load_json(f))
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Founders Fund", "website": BASE,
                 "type_hint": "vc", "country": "USA", "city": "San Francisco",
                 "founded": 2005, "ids": {"domain": "foundersfund.com"}})
        seen: set[str] = set()
        for c in rows:
            key = c.get("slug") or str(c["id"])
            name = _text(c.get("title"))
            if not name or key in seen:
                continue
            seen.add(key)
            website, cb = _links(c.get("profiles"))
            dom = domain(website)
            ids = {k: v for k, v in (("domain", dom), ("crunchbase", cb)) if v}
            w.write({"kind": "company", "key": key, "name": name, "domain": dom,
                     "category": _text(c.get("industry")) or None, "ids": ids or None})
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
        return w.counts
