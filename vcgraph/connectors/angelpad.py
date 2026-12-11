"""AngelPad (San Francisco / New York), the seed accelerator run by Thomas
Korte and Carine Magescas since 2010.

About 100 alumni companies, each tagged with portfolio categories: its batch
("ap4f" = AngelPad #4), sector tags, and "exited" for companies AngelPad lists
as exits (their blurbs mostly read "Acquired by ..."). Exited becomes an
"acquired" outcome with detail "Exited"; other companies get none. The site
gives no websites or batch dates.

Endpoint: https://angelpad.com/b/p/ , the WordPress archive of the portfolio
post type ("p"), 10 per page (``/b/p/page/N/``, about ten requests); each
``<article>`` carries its ``p-cat-*`` category classes, title and blurb.
robots.txt disallows nothing for generic agents; angelpad.com publishes a
privacy policy but no terms of use.
"""

from __future__ import annotations

import html
import re
import urllib.error

from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "angelpad"
META = {
    "name": "AngelPad alumni portfolio",
    "url": "https://angelpad.com/portfolio/",
    "license": "No explicit license; public portfolio pages (angelpad.com publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_ARCHIVE = "https://angelpad.com/b/p/"
_RAW = pf.RAW_DIR / SOURCE
_MAX_PAGES = 40
FIRM_KEY = "angelpad"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "AngelPad", "country": "USA",
    "city": "San Francisco", "website": "https://angelpad.com", "type_hint": "accelerator",
    "founded": 2010, "ids": {"domain": "angelpad.com"},
}
_SECTORS = {
    "mobilef": "Mobile", "saasf": "SaaS", "b2cf": "B2C", "apif": "API",
    "ad-tech": "Ad Tech", "big-data": "Big Data", "marketplace": "Marketplace",
    "dev-tools": "Dev Tools", "marketing": "Marketing", "hr": "HR", "sharing": "Sharing",
    "health": "Health", "mobility": "Mobility",
}


def _save(path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _RAW.glob("archive_*.html"):
        old.unlink()
    for n in range(1, _MAX_PAGES + 1):
        url = _ARCHIVE if n == 1 else f"{_ARCHIVE}page/{n}/"
        try:
            body = pf.get(url)
        except urllib.error.HTTPError as e:
            if e.code == 404 and n > 1:  # past the last page
                break
            raise
        if b'type-p ' not in body:
            if n == 1:
                raise RuntimeError("AngelPad archive has no portfolio posts; layout changed?")
            break
        _save(_RAW / f"archive_{n:02d}.html", body)
        if f"/b/p/page/{n + 1}/".encode() not in body:
            break
    pf.mark_fetched(SOURCE, endpoint=_ARCHIVE)


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def parse() -> dict[str, int]:
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for path in sorted(_RAW.glob("archive_*.html")):
            page = path.read_text(encoding="utf-8", errors="replace")
            for art in re.findall(r'<article id="post-\d+".*?</article>', page, re.S):
                m = re.match(r'<article id="post-(\d+)" class="([^"]*)"', art)
                link = re.search(r'<h2 class="entry-title"><a href="([^"]+)"[^>]*>(.*?)</a>', art, re.S)
                if not m or not link or " type-p " not in f" {m.group(2)} ":
                    continue
                key, classes = m.group(1), m.group(2).split()
                name = _text(link.group(2))
                if not name or key in seen:
                    continue
                seen.add(key)
                cats = [c[len("p-cat-"):] for c in classes if c.startswith("p-cat-")]
                blurb = _text((re.search(r'<div class="entry-excerpt">(.*?)</div>', art, re.S)
                               or [None, ""])[1])
                batch = next((int(b.group(1)) for c in cats
                              for b in [re.fullmatch(r"ap(\d+)f", c)] if b), None)
                if batch is None:
                    b = re.search(r"AngelPad\s*#\s*(\d+)", blurb)
                    batch = int(b.group(1)) if b else None
                sectors = [_SECTORS.get(c, c.replace("-", " ").title()) for c in cats
                           if c not in ("exited", "featured") and not re.fullmatch(r"ap\d+f", c)]
                w.write({
                    "kind": "company", "key": key, "name": name,
                    "category": ", ".join(sectors) or None,
                })
                w.write({
                    "kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                    "round_type": "accelerator",
                    "round_key": f"AngelPad #{batch}" if batch else None,
                })
                if "exited" in cats:
                    w.write({
                        "kind": "outcome", "company_key": key, "status": "acquired",
                        "as_of": as_of, "basis": "reported", "detail": "Exited",
                        "url": html.unescape(link.group(1)),
                    })
        return w.counts
