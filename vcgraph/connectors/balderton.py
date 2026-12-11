"""Balderton Capital portfolio, from https://www.balderton.com/companies/.

The WordPress page renders its company grid with FacetWP, 24 cards per page;
``?_paged=N`` returns page N server-side (~9 requests for ~215 companies).
Every card carries the WordPress post id, a status class (``status-live`` /
``status-exited``), a location class, the "City, Country" label, the company
website, the entry stage and year ("Series A in 2019") and, for exits, a label
such as "Acquired by Silae in 2023" or "IPO in 2010".

Status (stated by Balderton, as of the fetch date): an exit label decides it
("Acquired ..." -> acquired with that year as the exit date, "IPO ..." ->
ipo); otherwise "Exited" -> acquired and "Live" -> operating. Balderton does
not mark companies as shut down, so there are no "closed" outcomes here.

Terms: robots.txt only disallows site search. The legal information page
(https://www.balderton.com/legal/legal-information/) says site content is the
property of Balderton or its licensors; it says nothing about automated access.
Raw pages are cached gzip-compressed.
"""

from __future__ import annotations

import gzip
import html
import http.client
import re
import time
from pathlib import Path

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "balderton"
BASE = "https://www.balderton.com"
URL = BASE + "/companies/"
META = {
    "name": "Balderton Capital portfolio",
    "url": URL,
    "license": ("No explicit license; public portfolio page (see "
                "https://www.balderton.com/legal/legal-information/)"),
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "balderton"
_RAW = RAW_DIR / SOURCE

_CARD = re.compile(r'<div class="card [^"]*\btype-company\b[^"]*">')


def _get(url: str) -> bytes:
    """P.get, retrying a dropped connection mid-read (not covered by http.request)."""
    for attempt in range(3):
        try:
            return P.get(url)
        except (ConnectionError, http.client.IncompleteRead, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def _save(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(gzip.compress(body))
    tmp.replace(path)


def _load(path: Path) -> str:
    return gzip.decompress(path.read_bytes()).decode("utf-8", "replace")


def _text(s: str) -> str:
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return " ".join(html.unescape(s).split())


def _pages() -> list[Path]:
    return sorted(_RAW.glob("page*.html.gz"), key=lambda p: int(re.sub(r"\D", "", p.name)))


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _RAW.glob("page*.html.gz"):
        old.unlink()
    first = _get(URL)
    _save(_RAW / "page1.html.gz", first)
    m = re.search(r'"total_pages":(\d+)', first.decode("utf-8", "replace"))
    if not m:
        raise RuntimeError(f"{URL}: no FacetWP pager; page layout changed")
    total = min(int(m.group(1)), 50)
    for n in range(2, total + 1):
        _save(_RAW / f"page{n}.html.gz", _get(f"{URL}?_paged={n}"))
    P.mark_fetched(SOURCE, endpoint=URL + "?_paged=N", pages=total)


def _cards() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in _pages():
        page = _load(path)
        starts = [m.start() for m in _CARD.finditer(page)]
        for i, st in enumerate(starts):
            card = page[st:starts[i + 1] if i + 1 < len(starts) else len(page)]
            classes = re.match(r'<div class="([^"]*)"', card).group(1).split()
            pid = next((c[5:] for c in classes if re.fullmatch(r"post-\d+", c)), None)
            name = re.search(r'<h3 id="([^"]*)">(.*?)</h3>', card, re.S)
            if not pid or not name or pid in out:
                continue
            loc = re.search(r'<span class="label-M[^"]*">(.*?)</span>', card, re.S)
            site = re.search(r'<a class="mask" href="([^"]*)"', card)
            labels = [_text(x) for x in re.findall(r'<li class="list-inline-item">(.*?)</li>', card, re.S)]
            desc = re.search(r'<div class="text-powder[^"]*">(.*?)</div>', card, re.S)
            out[pid] = {
                "slug": name.group(1) or pid, "name": _text(name.group(2)),
                "status": next((c[7:] for c in classes if c in ("status-live", "status-exited")), None),
                "loc_class": next((c[9:] for c in classes if c.startswith("location-")), None),
                "sector": next((c[7:] for c in classes if c.startswith("sector-")), None),
                "location": _text(loc.group(1)) if loc else None,
                "website": html.unescape(site.group(1)) if site else None,
                "labels": [x for x in labels if x],
                "description": _text(desc.group(1)) if desc else None,
            }
    return out


_YEAR = re.compile(r"\b((?:19|20)\d\d)\b")


def _round(stage: str) -> tuple[str, str | None]:
    s = stage.lower().replace("round", "").strip(" ,")
    if s.startswith("pre-seed") or s.startswith("pre seed"):
        return "pre_seed", None
    if s.startswith("seed"):
        return "seed", None
    m = re.match(r"series ([a-z])\b", s)
    if m:
        return "venture", m.group(1).upper()
    if s.startswith("secondary"):
        return "secondary", None
    if s.startswith("growth") or s.startswith("venture"):
        return "venture", None
    return "unknown", None


def _exit(label: str) -> str | None:
    s = label.lower()
    if re.search(r"\b(closed|shut ?down|wound up|liquidat|insolv|administration|dissolved)\b", s):
        return "closed"
    if re.search(r"\b(ipo|listed|public|nasdaq|nyse|lse)\b", s):
        return "ipo"
    if re.search(r"\b(acquired|merged|merger|sold|acquisition)\b", s):
        return "acquired"
    return None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    sector_names = {
        "ai-machine-learning": "AI & machine learning", "consumer": "Consumer",
        "cyber-security": "Cyber security", "digital-health": "Digital health",
        "enterprise": "Enterprise", "fintech": "Fintech", "resilience": "Resilience",
        "sustainable-tech": "Sustainable tech", "other": "Other",
    }
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Balderton Capital",
                 "website": "https://www.balderton.com", "type_hint": "vc",
                 "country": "GBR", "city": "London",
                 "ids": {"domain": "balderton.com"}})
        used: set[str] = set()
        for pid, c in sorted(_cards().items(), key=lambda kv: kv[1]["name"].lower()):
            key = c["slug"] if c["slug"] not in used else f"{c['slug']}-{pid}"
            used.add(key)
            city, iso = P.split_location(c["location"])
            if not iso and c["loc_class"]:
                iso = P.country(c["loc_class"].replace("-", " "))
            dom = domain(c["website"])
            w.write({
                "kind": "company", "key": key, "name": c["name"], "domain": dom,
                "country": iso, "city": city,
                "category": sector_names.get(c["sector"] or "", c["sector"]),
                "ids": {"domain": dom} if dom else None,
            })
            entry = next((l for l in c["labels"] if _exit(l) is None), None)
            exits = [l for l in c["labels"] if _exit(l)]
            year = _YEAR.search(entry or "")
            stage = _YEAR.sub("", entry or "").replace(" in", " ").strip(" ,")
            rtype, rcode = _round(stage) if stage else ("unknown", None)
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                "date": year.group(1) if year else None,
                "round_type": rtype, "round_code": rcode,
            })
            status, detail, date = None, None, None
            if exits:
                detail = exits[0]
                status = _exit(detail)
                y = _YEAR.search(detail)
                date = y.group(1) if y else None
            elif c["status"] == "exited":
                status, detail = "acquired", "Exited"
            elif c["status"] == "live":
                status, detail = "operating", "Live"
            if status:
                w.write({"kind": "outcome", "company_key": key, "status": status,
                         "as_of": as_of, "basis": "reported", "detail": detail,
                         "date": date})
        return w.counts
