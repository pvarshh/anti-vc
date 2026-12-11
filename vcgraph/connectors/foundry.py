"""Foundry (Foundry Group, Boulder) portfolio, from https://foundry.vc/portfolio/.

A static (Hugo) page, one request. Each card carries a bucket -- "Active
Companies", "Partner Funds" or "Exits" -- plus name, logo path (whose folder
is the slug), HQ location, the website for active companies, and for exits an
exit line ("Acquired by Comcast", "NASDAQ:AVDX"). No dates or rounds.
Partner funds (Foundry's commitments to other venture funds) are not
portfolio companies and are skipped.

Status mapping (stated by Foundry, as of the fetch date): Active Companies ->
operating; Exits -> ipo when the exit line is a stock ticker, otherwise
acquired (detail keeps the line).

Terms: foundry.vc has no terms-of-use page; robots.txt allows everything.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "foundry"
BASE = "https://foundry.vc"
URL = BASE + "/portfolio/"
META = {
    "name": "Foundry portfolio",
    "url": URL,
    "license": "No explicit license; public portfolio page (foundry.vc has no terms of use)",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "foundry"
_RAW = RAW_DIR / SOURCE

_CARD = re.compile(r"<(a|div)\s+([^>]*\bclass=\"?card\b[^>]*)>(.*?)</\1>", re.S)
_TICKER = re.compile(r"^[A-Z]{2,8}\s*:\s*[A-Z.]+$")
# Canadian province codes; P.split_location would read e.g. "SK" as Slovakia.
_CA_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}


def _location(loc: str | None) -> tuple[str | None, str | None]:
    parts = [p.strip() for p in (loc or "").split(",")]
    if len(parts) == 2 and parts[1] in _CA_PROVINCES:
        return parts[0] or None, "CAN"
    return P.split_location(loc)


def _attr(attrs: str, name: str) -> str | None:
    m = re.search(r"\b" + name + r"""=(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", attrs)
    if not m:
        return None
    return html.unescape(next(g for g in m.groups() if g is not None))


def _cards(page: str) -> list[dict]:
    out = []
    for m in _CARD.finditer(page):
        attrs, body = m.group(2), m.group(3)
        img = re.search(r"<img\s+([^>]*)>", body)
        src = _attr(img.group(1), "src") if img else None
        slug_m = re.search(r"/portfolio/([^/]+)/", src or "")
        loc = re.search(r"class=\"?loc\"?>([^<]*)<", body)
        ext = re.search(r"class=\"?exit-text\"?>([^<]*)<", body)
        out.append({
            "bucket": _attr(attrs, "data-bucket"),
            "slug": slug_m.group(1) if slug_m else None,
            "name": (_attr(img.group(1), "alt") if img else None) or _attr(attrs, "data-name"),
            "website": _attr(attrs, "href") if m.group(1) == "a" else None,
            "location": html.unescape(loc.group(1)).strip() if loc else None,
            "exit": html.unescape(ext.group(1)).strip() if ext else None,
        })
    return out


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    path = raw / "portfolio.html"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    if not _cards(body.decode("utf-8", "replace")):
        raise RuntimeError(f"{SOURCE}: no cards found in {URL}; page layout changed?")
    tmp = path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    P.mark_fetched(SOURCE, endpoint=URL)


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    cards = _cards((_RAW / "portfolio.html").read_text(encoding="utf-8"))
    seen: set[str] = set()
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Foundry", "website": BASE,
                 "type_hint": "vc", "country": "USA", "city": "Boulder",
                 "ids": {"domain": "foundry.vc"}})
        for c in cards:
            if c["bucket"] not in ("company", "exit") or not c["name"]:
                continue
            key = c["slug"] or re.sub(r"[^a-z0-9]+", "-", c["name"].lower()).strip("-")
            if key in seen:
                continue
            seen.add(key)
            city, country = _location(c["location"])
            dom = domain(c["website"])
            w.write({"kind": "company", "key": key, "name": c["name"], "domain": dom,
                     "country": country, "city": city,
                     "ids": {"domain": dom} if dom else None})
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
            if c["bucket"] == "company":
                status, detail = "operating", "Active Companies"
            else:
                line = c["exit"]
                status = "ipo" if line and _TICKER.match(line) else "acquired"
                detail = f"Exits: {line}" if line else "Exits"
            w.write({"kind": "outcome", "company_key": key, "status": status,
                     "as_of": as_of, "basis": "reported", "detail": detail[:200]})
        return w.counts
