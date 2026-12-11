"""Village Global (San Francisco), an early-stage ("pre-seed to unicorn")
venture firm backed by a network of founders.

About 55 portfolio companies the site lists, with website, categories and a
one-line description. No status is published, so this source yields no
outcomes.

Endpoint: https://www.villageglobal.com/portfolio , a Webflow page rendering
each company as a ``portfolio-card`` (``data-company-slug`` plus website
link; one request). robots.txt only names a sitemap. The terms of service
(https://www.villageglobal.com/legal/terms-of-service) say nothing about
robots or scraping; they ask users not to access "the Service by any means
other than through the interface that is provided", which a plain GET of the
public page is.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "villageglobal"
META = {
    "name": "Village Global portfolio",
    "url": "https://www.villageglobal.com/portfolio",
    "license": "No explicit license; public portfolio page "
               "(see https://www.villageglobal.com/legal/terms-of-service)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://www.villageglobal.com/portfolio"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "village-global"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Village Global", "country": "USA",
    "city": "San Francisco", "website": "https://www.villageglobal.com", "type_hint": "vc",
    "ids": {"domain": "villageglobal.com"},
}


def fetch(refresh: bool = False) -> None:
    page = _RAW / "portfolio.html"
    if page.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = pf.get(_URL)
    if b"portfolio-card-link" not in body:
        raise RuntimeError("Village Global portfolio page has no cards; layout changed?")
    pf.raw_dir(SOURCE)
    tmp = page.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(page)
    pf.mark_fetched(SOURCE, endpoint=_URL)


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def parse() -> dict[str, int]:
    page = (_RAW / "portfolio.html").read_text(encoding="utf-8", errors="replace")
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        # Each card ends with its website link; the slug sits on the card's
        # opening tag, just before.
        for m in re.finditer(r'<a href="([^"]+)" class="portfolio-card-link[^"]*">'
                             r'<div class="heading-small">(.*?)</div>', page, re.S):
            name = _text(m.group(2))
            start = page.rfind('class="portfolio-card w-dyn-item"', 0, m.start())
            head = page[max(0, start - 200):m.start()]
            slug = re.findall(r'data-company-slug="([^"]+)"', head)
            key = slug[-1] if slug else _slug(name)
            if not name or not key or key in seen:
                continue
            seen.add(key)
            dom = domain(html.unescape(m.group(1)))
            cats = [_text(c) for c in re.findall(
                r'<div[^>]*class="label text-color-secondary">(.*?)</div>', page[start:m.start()], re.S)]
            cats = [c for c in cats if c and c.lower() != "founders"]
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "category": ", ".join(dict.fromkeys(cats)) or None,
                "ids": {"domain": dom} if dom else None,
            })
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
        return w.counts
