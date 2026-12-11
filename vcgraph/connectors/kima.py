"""Kima Ventures (Paris), Xavier Niel's fund: "the most active business angel in
the world", writing one-off 150k tickets in about 100 new deals a year, "any
stage, deal size & sector".

About 1,000 portfolio companies, each with website, country and sectors. The
site publishes no status, so this source yields no outcomes; it is a
portfolio list for the resolver to match against sources that do.

Endpoint: https://www.kimaventures.com/portfolio , a Next.js page whose
``__NEXT_DATA__`` JSON carries the full company list (one request).
robots.txt is absent (404) and the site publishes no terms of use.
"""

from __future__ import annotations

import json
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "kima"
META = {
    "name": "Kima Ventures portfolio",
    "url": "https://www.kimaventures.com/portfolio",
    "license": "No explicit license; public portfolio page (kimaventures.com publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://www.kimaventures.com/portfolio"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "kima-ventures"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Kima Ventures", "country": "FRA",
    "city": "Paris", "website": "https://www.kimaventures.com", "type_hint": "vc",
    "ids": {"domain": "kimaventures.com"},
}


def _companies(page: str) -> list[dict]:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise RuntimeError("Kima portfolio page has no __NEXT_DATA__; layout changed?")
    data = json.loads(m.group(1))
    companies = (data.get("props") or {}).get("pageProps", {}).get("companies")
    if not isinstance(companies, list):
        raise RuntimeError("Kima __NEXT_DATA__ has no companies list; layout changed?")
    return companies


def fetch(refresh: bool = False) -> None:
    page = _RAW / "portfolio.html"
    if page.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = pf.get(_URL)
    _companies(body.decode("utf-8", "replace"))  # check before overwriting the cache
    pf.raw_dir(SOURCE)
    tmp = page.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(page)
    pf.mark_fetched(SOURCE, endpoint=_URL)


def parse() -> dict[str, int]:
    companies = _companies((_RAW / "portfolio.html").read_text(encoding="utf-8", errors="replace"))
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for c in companies:
            key, name = str(c.get("id") or ""), " ".join((c.get("name") or "").split())
            if not key or not name or key in seen:
                continue
            seen.add(key)
            dom = domain(c.get("url"))
            ctry = c.get("country") or {}
            sectors = [s.get("name") for s in c.get("sector") or [] if isinstance(s, dict)]
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": pf.country(ctry.get("code")) or pf.country(ctry.get("name")),
                "category": ", ".join(s for s in sectors if s) or None,
                "ids": {"domain": dom} if dom else None,
            })
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
        return w.counts
