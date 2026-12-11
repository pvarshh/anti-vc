"""Rock Health Capital portfolio (digital-health seed fund, San Francisco).

About 70 companies. The portfolio grid tags each company with categories, one
of which is "exited"; each company's popup card adds its website and a short
blurb that often names the exit, e.g. "(Acquired by Genoa)".

Endpoints: https://rockhealthcapital.com/portfolio/ (the grid) and, per
company, the grid's own popup URL on rockhealth.com
(``/companies/<slug>/?dp_action=dfg_popup_fetch...``). robots.txt allows both
and sets Crawl-delay: 10, which fetch() honours (about 12 minutes). Neither
site publishes terms of use, only a privacy policy.

Status: companies tagged "exited" -> acquired, or ipo when the blurb says the
company went public. Untagged companies get no outcome (the site does not
say they are operating, and it may drop failed companies).
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "rockhealth"
META = {
    "name": "Rock Health Capital portfolio",
    "url": "https://rockhealthcapital.com/portfolio/",
    "license": "No explicit license; public portfolio page (no terms of use published)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://rockhealthcapital.com/portfolio/"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "rock-health"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Rock Health Capital", "country": "USA",
    "city": "San Francisco", "website": "https://rockhealthcapital.com", "type_hint": "vc",
    "founded": 2010, "ids": {"domain": "rockhealthcapital.com"},
}
_REGIONS = {"east-coast", "west-coast", "central", "international", "exited"}
_IPO = re.compile(r"\bIPO\b|went public|going public|public via|\bSPAC\b|Nasdaq|NYSE", re.I)


def _items(page: str):
    """(slug, name, categories, popup_url) per grid item."""
    for m in re.finditer(r'<article id="post-\d+" class="dp-dfg-item ([^"]*)"\s+'
                         r'data-ajax-url="([^"]+)".*?<h2 class="entry-title">(.*?)</h2>', page, re.S):
        classes, url, name = m.groups()
        url = html.unescape(url)
        slug = re.search(r"/companies/([^/?]+)/", url)
        cats = re.findall(r"company-category-([a-z0-9-]+)", classes)
        if slug:
            yield slug.group(1), html.unescape(re.sub(r"<[^>]+>", "", name)).strip(), cats, url


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    page = pf.get(_URL).decode("utf-8", "replace")
    items = list(_items(page))
    if not items:
        raise RuntimeError("Rock Health portfolio grid not found; layout changed?")
    pf.raw_dir(SOURCE)
    (_RAW / "portfolio.html").write_text(page, encoding="utf-8")
    for slug, _, _, url in items:
        dest = _RAW / "companies" / f"{slug}.html"
        if dest.exists() and not refresh:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(pf.get(url))
    pf.mark_fetched(SOURCE, endpoint=_URL)


def _card(slug: str) -> tuple[str | None, str | None]:
    """(website, blurb) from a company's popup card."""
    p = _RAW / "companies" / f"{slug}.html"
    if not p.exists():
        return None, None
    s = p.read_text(encoding="utf-8", errors="replace")
    link = re.search(r'<a class="dp_field_link" href="([^"]+)"', s)
    tease = re.search(r'<p class="company-tease">(.*?)</p>', s, re.S)
    blurb = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", tease.group(1))).split()) if tease else None
    return (html.unescape(link.group(1)) if link else None), blurb


def parse() -> dict[str, int]:
    page = (_RAW / "portfolio.html").read_text(encoding="utf-8", errors="replace")
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for slug, name, cats, _ in _items(page):
            if not name or slug in seen:
                continue
            seen.add(slug)
            website, blurb = _card(slug)
            dom = domain(website)
            topics = [c.replace("-", " ") for c in cats if c not in _REGIONS]
            w.write({
                "kind": "company", "key": slug, "name": name, "domain": dom,
                "category": ", ".join(topics) or None, "ids": {"domain": dom} if dom else None,
            })
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                     "round_type": "unknown"})
            if "exited" in cats:
                note = re.search(r"\(([^()]*(?:acquired|merged|ipo|public|spac)[^()]*)\)", blurb or "", re.I)
                w.write({
                    "kind": "outcome", "company_key": slug,
                    "status": "ipo" if note and _IPO.search(note.group(1)) else "acquired",
                    "as_of": as_of, "basis": "reported",
                    "detail": f"Rock Health: exited ({note.group(1)})" if note else "Rock Health: exited",
                    "url": f"https://rockhealth.com/companies/{slug}/",
                })
        return w.counts
