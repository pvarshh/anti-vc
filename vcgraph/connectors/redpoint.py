"""Redpoint Ventures portfolio, from https://www.redpoint.com/companies/.

The site is a Gatsby app over a Sanity CMS. Its own page-data file,
``/page-data/companies/page-data.json`` (one request), lists every company
(~240) with website, sectors, Redpoint's entry stage ("Seed", "Series A",
"Series B", "Series C or Later"), an investment date, and a short excerpt that
often says the exact entry round ("We partnered for their Series D in 2012")
and, for some exits, the outcome in prose ("HomeAway was acquired by Expedia
in 2015.", "... through their IPO in 2018.").

Status mapping (stated by Redpoint in the excerpt, as of the fetch date): "was
acquired by X [in YYYY]" -> acquired, "through their IPO in [Month] YYYY" ->
ipo, with that date. Companies whose excerpt states no outcome get none;
Redpoint does not label current companies.

The investment date is the CMS ``investmentDate``; a January 1st date is a
year placeholder (the excerpt gives only the year), so it is cut to YYYY.

Terms: https://www.redpoint.com/terms-of-use/ (text in its page-data JSON)
says nothing about automated access or copying. robots.txt allows all.
"""

from __future__ import annotations

import re
from typing import Any

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "redpoint"
BASE = "https://www.redpoint.com"
URL = BASE + "/companies/"
ENDPOINT = BASE + "/page-data/companies/page-data.json"
TERMS = BASE + "/terms-of-use/"
META = {
    "name": "Redpoint Ventures portfolio",
    "url": URL,
    "license": f"No explicit license; public portfolio page (see {TERMS})",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "redpoint"
_RAW = RAW_DIR / SOURCE

_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
_YEAR = r"((?:19|20)\d\d)"
_ACQ = re.compile(r"\bacquired\s+by\s+([^.,;]+?)(?:\s+in\s+(?:([A-Za-z]+)\s+)?" + _YEAR + r")?\s*(?:[.,;]|$)", re.I)
_IPO = re.compile(r"\b(?:through\s+their\s+IPO|went\s+public)\s+in\s+(?:([A-Za-z]+)\s+)?" + _YEAR, re.I)
_ENTRY = re.compile(r"\b(?:partnered\s+for|invested\s+in)\s+(?:their|[^.]*?'s)\s+(Pre-Seed|Seed|Series\s+[A-Z])\b", re.I)


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    path = raw / "page-data.json"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    data = P.get_json(ENDPOINT)
    if not _nodes(data):
        raise RuntimeError(f"{SOURCE}: no companies in {ENDPOINT}; site changed?")
    P.save_json(path, data)
    P.mark_fetched(SOURCE, endpoint=ENDPOINT)


def _nodes(data: Any) -> list[dict]:
    try:
        edges = data["result"]["data"]["companies"]["edges"]
    except (KeyError, TypeError):
        return []
    return [e["node"] for e in edges if isinstance(e, dict) and isinstance(e.get("node"), dict)]


def _excerpt(n: dict) -> str:
    parts = []
    for block in n.get("_rawExcerpt") or []:
        for child in (block or {}).get("children") or []:
            if isinstance(child, dict) and isinstance(child.get("text"), str):
                parts.append(child["text"])
        parts.append(" ")
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _sentence(text: str, pos: int) -> str:
    prev = text.rfind(". ", 0, pos)
    start = prev + 2 if prev >= 0 else 0
    end = text.find(". ", pos)
    return text[start:end + 1 if end >= 0 else len(text)].strip()


def _date(month: str | None, year: str) -> str:
    m = _MONTHS.get((month or "").lower())
    return f"{year}-{m:02d}" if m else year


def _outcome(text: str) -> tuple[str, str | None, str] | None:
    """(status, date, sentence) stated in the excerpt."""
    m = _ACQ.search(text)
    if m:
        return "acquired", _date(m.group(2), m.group(3)) if m.group(3) else None, _sentence(text, m.start())
    m = _IPO.search(text)
    if m:
        return "ipo", _date(m.group(1), m.group(2)), _sentence(text, m.start())
    return None


def _round(text: str, stage: str | None) -> tuple[str, str | None]:
    m = _ENTRY.search(text)
    label = (m.group(1) if m else stage or "").strip().lower()
    if label in ("pre-seed", "pre seed"):
        return "pre_seed", None
    if label == "seed":
        return "seed", None
    m2 = re.fullmatch(r"series\s+([a-z])", label)
    if m2:
        return "venture", m2.group(1).upper()
    if label.startswith("series"):  # "Series C or Later"
        return "venture", None
    return "unknown", None


def _inv_date(v: Any) -> str | None:
    if not isinstance(v, str) or not re.fullmatch(r"(19|20)\d\d-\d\d-\d\d", v):
        return None
    return v[:4] if v.endswith("-01-01") else v


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    nodes = _nodes(P.load_json(_RAW / "page-data.json"))
    seen: set[str] = set()
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Redpoint Ventures",
                 "website": BASE, "type_hint": "vc", "country": "USA",
                 "ids": {"domain": "redpoint.com"}})
        for n in nodes:
            slug = ((n.get("slug") or {}).get("current") or n.get("_id") or "").strip()
            if not slug or slug in seen:
                continue
            seen.add(slug)
            dom = domain(n.get("link") if isinstance(n.get("link"), str) else None)
            sectors = [s.get("title") for s in n.get("sectors") or [] if isinstance(s, dict) and s.get("title")]
            w.write({"kind": "company", "key": slug, "name": (n.get("title") or slug).strip(),
                     "domain": dom, "category": "|".join(sectors) or None,
                     "ids": {"domain": dom} if dom else None})
            text = _excerpt(n)
            stages = [s.get("title") for s in n.get("stage") or [] if isinstance(s, dict)]
            rtype, rcode = _round(text, stages[0] if stages else None)
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                     "date": _inv_date(n.get("investmentDate")),
                     "round_type": rtype, "round_code": rcode})
            out = _outcome(text)
            if out:
                w.write({"kind": "outcome", "company_key": slug, "status": out[0],
                         "as_of": as_of, "date": out[1], "basis": "reported",
                         "detail": out[2][:200], "url": f"{URL}{slug}/"})
        return w.counts
