"""Khosla Ventures portfolio, from https://www.khoslaventures.com/portfolio.

Webflow site. The portfolio page shows a few companies per sector and links
to one page per sector (``/category/<slug>``, 8 of them) plus a "Select
Exits" page (``/category/exits``); together they list every company card
(~10 requests). A card has the company name, website, Khosla's entry stage
("Seed" / "Early" / "Growth") and, for exited companies, a label: a stock
ticker ("NASDAQ: GTLB") or an acquirer ("M&A: Databricks"). Cards have no
company page, dates or locations, so the company key is a slug of the name.

Status mapping (stated by Khosla, as of the fetch date): an exchange ticker
-> ipo, "M&A: <acquirer>" -> acquired. Cards without a label get no outcome:
Khosla does not say they are still operating.

Terms: robots.txt has no rules. The site publishes a privacy policy but no
terms of use.
"""

from __future__ import annotations

import html
import re
from typing import Any

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "khosla"
BASE = "https://www.khoslaventures.com"
URL = BASE + "/portfolio"
META = {
    "name": "Khosla Ventures portfolio",
    "url": URL,
    "license": "No explicit license; public portfolio page (no terms of use published)",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "khosla"
_RAW = RAW_DIR / SOURCE
_MAX_PAGES = 60  # guard against pagination loops

_CARD = re.compile(r'<a\b[^>]*class="company-card-wrapper[^"]*"[^>]*>', re.I)
_CATEGORY_LINK = re.compile(r'href="(/category/[a-z0-9-]+)"', re.I)
_NEXT = re.compile(r'<a\b[^>]*href="(\?[A-Za-z0-9_]+_page=\d+)"[^>]*class="[^"]*w-pagination-next', re.I)
_ROUND = {"seed": "seed", "early": "venture", "growth": "venture"}
_EXCHANGE = re.compile(r"^(NYSE|NASDAQ|NYSE American|AMEX|LSE|TSX|ASX|HKEX|SIX|Euronext|OTC)\b",
                       re.I)


def _file(path: str) -> Any:
    name = path.strip("/").replace("/", "-").replace("?", "-").replace("=", "-") or "portfolio"
    return _RAW / f"{name}.html"


def _save(path: str, body: bytes) -> None:
    f = _file(path)
    tmp = f.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(f)


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    _RAW.mkdir(parents=True, exist_ok=True)
    for old in _RAW.glob("*.html"):
        old.unlink()
    main = P.get(URL)
    _save("/portfolio", main)
    text = main.decode("utf-8", "replace")
    cats = list(dict.fromkeys(_CATEGORY_LINK.findall(text) + ["/category/exits"]))
    pages = list(cats)
    done: set[str] = set()
    while pages and len(done) < _MAX_PAGES:
        path = pages.pop(0)
        if path in done:
            continue
        done.add(path)
        body = P.get(BASE + path)
        _save(path, body)
        for nxt in _NEXT.findall(body.decode("utf-8", "replace")):
            pages.append(path.split("?")[0] + html.unescape(nxt))
    P.mark_fetched(SOURCE, endpoint=URL, pages=sorted(done))


def _text(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _div(seg: str, cls: str) -> str:
    m = re.search(r'<div\b[^>]*class="' + cls + r'(?:\s[^"]*)?"[^>]*>(.*?)</div>', seg, re.S)
    return _text(m.group(1)) if m else ""


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _cards(page: str) -> list[dict[str, str]]:
    out = []
    tags = list(_CARD.finditer(page))
    for i, m in enumerate(tags):
        seg = page[m.end(): tags[i + 1].start() if i + 1 < len(tags) else len(page)]
        seg = seg.split("</a>", 1)[0]
        href = re.search(r'href="([^"]*)"', m.group(0))
        alt = re.search(r'<img\b[^>]*alt="([^"]*)"', seg)
        name = _div(seg, "back-company-title") or (html.unescape(alt.group(1)).strip() if alt else "")
        if not name:
            continue
        out.append({"name": name, "website": html.unescape(href.group(1)) if href else "",
                    "round": _div(seg, "fund-round-text"),
                    "label": _div(seg, "stock-ticker-text")})
    return out


def _category(page: str) -> str | None:
    m = re.search(r"<title>(.*?)</title>", page, re.S)
    t = _text(m.group(1)) if m else ""
    t = re.sub(r"^Khosla Ventures\s*[-|–]\s*", "", t).strip()
    return None if not t or t.lower() in ("portfolio", "select exits", "exits") else t


def _outcome(label: str) -> str | None:
    if re.match(r"^(M&A|Acquired|Merged)\b", label, re.I):
        return "acquired"
    if _EXCHANGE.match(label) or re.match(r"^(IPO|SPAC)\b", label, re.I):
        return "ipo"
    return None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    comps: dict[str, dict[str, Any]] = {}
    files = sorted(_RAW.glob("*.html"), key=lambda p: (p.name != "portfolio.html", p.name))
    for f in files:
        page = f.read_text(encoding="utf-8", errors="replace")
        cat = _category(page) if f.name != "portfolio.html" else None
        for card in _cards(page):
            key = _slug(card["name"])
            if not key:
                continue
            c = comps.setdefault(key, {"name": card["name"], "website": "", "round": "",
                                       "label": "", "cats": []})
            for k in ("website", "round", "label"):
                c[k] = c[k] or card[k]
            if cat and cat not in c["cats"]:
                c["cats"].append(cat)
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Khosla Ventures", "website": BASE,
                 "type_hint": "vc", "country": "USA", "city": "Menlo Park",
                 "founded": 2004, "ids": {"domain": "khoslaventures.com"}})
        for key, c in comps.items():
            dom = domain(c["website"])
            w.write({"kind": "company", "key": key, "name": c["name"], "domain": dom,
                     "category": "; ".join(c["cats"]) or None,
                     "ids": {"domain": dom} if dom else None})
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": _ROUND.get(c["round"].lower(), "unknown")})
            status = _outcome(c["label"])
            if status:
                w.write({"kind": "outcome", "company_key": key, "status": status,
                         "as_of": as_of, "basis": "reported", "detail": c["label"][:120]})
        return w.counts
