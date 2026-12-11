"""Startup Wise Guys (Tallinn) accelerator portfolio.

About 300 companies from SWG's B2B accelerator batches (SaaS, fintech, cyber,
sustainability, ...) and direct investments, each with a status label that
SWG maintains: Active, Active/Partial exit or Exit. Also batch, headquarters
country, investment year and website.

Endpoint: https://startupwiseguys.com/portfolio/ (one HTML page; every card
carries a ``data-details`` JSON blob). robots.txt allows it; the site has a
privacy statement and cookie policy but no terms of use restricting automated
access.

Status mapping: Exit -> acquired (the user's rule for "Exited"; SWG does not
say whether the exit was a trade sale or a secondary), Active and
Active/Partial exit -> operating.
"""

from __future__ import annotations

import html
import json
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "startupwiseguys"
META = {
    "name": "Startup Wise Guys portfolio",
    "url": "https://startupwiseguys.com/portfolio/",
    "license": "No explicit license; public portfolio page (no terms of use published)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://startupwiseguys.com/portfolio/"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "startup-wise-guys"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Startup Wise Guys", "country": "EST",
    "city": "Tallinn", "website": "https://startupwiseguys.com", "type_hint": "accelerator",
    "founded": 2012, "ids": {"domain": "startupwiseguys.com"},
}
_STATUS = {"active": "operating", "active/partial exit": "operating", "exit": "acquired",
           "exited": "acquired"}
# Batches that are not accelerator cohorts.
_NOT_ACCELERATOR = {"direct", "founders club"}


def fetch(refresh: bool = False) -> None:
    page = _RAW / "portfolio.html"
    if page.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = pf.get(_URL)
    if b"data-details" not in body:
        raise RuntimeError("SWG portfolio page has no data-details cards; layout changed?")
    pf.raw_dir(SOURCE)
    tmp = page.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(page)
    pf.mark_fetched(SOURCE, endpoint=_URL)


def _cards(text: str):
    for m in re.finditer(r'data-details="([^"]*)"', text):
        try:
            yield json.loads(html.unescape(m.group(1)))
        except json.JSONDecodeError:
            continue


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _country(v: str | None) -> str | None:
    """'Estonia, Turkey' -> EST (first listed); '"Virgin Islands, British"' -> VGB."""
    v = (v or "").strip().strip('"')
    if v.lower() == "virgin islands, british":
        return "VGB"
    for part in v.split(","):
        iso = pf.country(re.sub(r"\(.*?\)", "", part))
        if iso:
            return iso
    return None


def _year(v: str | None) -> int | None:
    m = re.search(r"\b(19[89]\d|20[0-4]\d)\b", v or "")
    return int(m.group(1)) if m else None


def parse() -> dict[str, int]:
    text = (_RAW / "portfolio.html").read_text(encoding="utf-8", errors="replace")
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for d in _cards(text):
            name = html.unescape(d.get("title") or "").strip()
            if not name:
                continue
            key = d.get("slug") or _slugify(name)
            if key in seen:
                continue
            seen.add(key)
            info = {i.get("slug"): re.sub(r"<[^>]+>", "", html.unescape(i.get("value") or "")).strip()
                    for i in d.get("info-items") or []}
            links = {l.get("title"): (l.get("value") or "").strip() for l in d.get("links") or []}
            website = links.get("Website") or d.get("url") or ""
            dom = domain(website)
            vertical = re.sub(r"<[^>]+>", " ", html.unescape(d.get("vertical") or "")).split()
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": _country(d.get("countryTitle") or info.get("country")),
                "category": " ".join(vertical) or None,
                "founded": _year(info.get("founding-date")),
                "ids": {"domain": dom} if dom else None,
            })
            batch = d.get("batch") or info.get("batch") or ""
            inv_year = _year(info.get("investment-year")) or _year(batch)
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                "date": str(inv_year) if inv_year else None,
                "round_type": "unknown" if batch.strip().lower() in _NOT_ACCELERATOR or not batch
                else "accelerator",
            })
            label = info.get("status") or ""
            status = _STATUS.get(label.strip().lower())
            if status:
                w.write({
                    "kind": "outcome", "company_key": key, "status": status, "as_of": as_of,
                    "basis": "reported", "detail": f"SWG status: {label}", "url": _URL,
                })
        return w.counts
