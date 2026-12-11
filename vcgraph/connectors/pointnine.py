"""Point Nine portfolio, from https://www.pointnine.com/companies.

Point Nine (Berlin seed fund, investing since 2008) publishes its portfolio as
a Webflow CMS list, 25 companies per page (``?<id>_page=N``, ~10 requests).
Each entry has the name, website (sometimes only a Crunchbase link), Point
Nine's entry step (Pre-seed / Seed / Series A / Later-stage) and its year, city
and country, sector tags, a description and a status.

Status (stated by Point Nine, as of the fetch date): "Active" -> operating,
"Acquired" -> acquired, "IPO" -> ipo, "RIP" -> closed (Point Nine's label for
companies that shut down).

A Crunchbase organization URL given as the website becomes a ``crunchbase`` id
(``/organization/<slug>``, the permalink form used by the Crunchbase exports).

Terms: robots.txt allows everything. The imprint (https://www.pointnine.com/
imprint) and privacy policy contain no terms of use or restriction on
automated access. Raw pages are cached gzip-compressed.
"""

from __future__ import annotations

import gzip
import html
import http.client
import re
import time
import unicodedata
from pathlib import Path

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "pointnine"
BASE = "https://www.pointnine.com"
URL = BASE + "/companies"
META = {
    "name": "Point Nine portfolio",
    "url": URL,
    "license": ("No explicit license; public portfolio page (imprint at "
                "https://www.pointnine.com/imprint has no terms of use)"),
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "pointnine"
_RAW = RAW_DIR / SOURCE

_STATUS = {"active": "operating", "acquired": "acquired", "ipo": "ipo",
           "rip": "closed", "closed": "closed", "exited": "acquired",
           "exit": "acquired", "merged": "acquired", "public": "ipo"}
_NEXT = re.compile(r'href="(\?[^"]*_page=\d+)"[^>]*class="w-pagination-next')
_ITEM = 'class="cms_ci is-companies w-dyn-item"'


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


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "x"


def _pages() -> list[Path]:
    return sorted(_RAW.glob("page*.html.gz"), key=lambda p: int(re.sub(r"\D", "", p.name)))


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _RAW.glob("page*.html.gz"):
        old.unlink()
    url: str | None = URL
    n = 0
    while url and n < 60:
        n += 1
        body = _get(url)
        _save(_RAW / f"page{n}.html.gz", body)
        m = _NEXT.search(body.decode("utf-8", "replace"))
        url = URL + html.unescape(m.group(1)) if m else None
    P.mark_fetched(SOURCE, endpoint=URL + "?<list>_page=N", pages=n)


def _field(item: str, pattern: str) -> str | None:
    m = re.search(pattern, item, re.S)
    return _text(m.group(1)) if m and _text(m.group(1)) else None


def _items() -> list[dict]:
    out = []
    for path in _pages():
        page = _load(path)
        for item in page.split(_ITEM)[1:]:
            name = _field(item, r'<div sort="name">(.*?)</div>')
            if not name:
                continue
            flex = re.findall(r'<div class="company_flex-block">(.*?)</div></div>', item, re.S)
            status = None
            if flex:
                vals = re.findall(r"<div>([^<]*)</div>", flex[-1] + "</div>")
                status = html.unescape(vals[-1]).strip() if vals else None
            city = None
            for f in flex:
                parts = re.findall(r"<div(?: class=\"[^\"]*\")?>([^<]*)</div>", f + "</div>")
                # flag emoji, city, hidden country
                if len(parts) >= 2 and not re.fullmatch(r"\d{4}", parts[1].strip()):
                    city = html.unescape(parts[1]).strip() or None
                    break
            out.append({
                "name": name,
                "website": (re.search(r'<a target="_blank" href="([^"]*)" class="company_card-inline', item)
                            or re.search(r'href="([^"]*)" class="company_card-inline', item)),
                "status": status,
                "city": city,
                "country": _field(item, r'<div fs-list-field="country">(.*?)</div>'),
                "stage": _field(item, r'<div tooltip="step">(.*?)</div>')
                or _field(item, r'<div fs-list-field="investment">(.*?)</div>'),
                "year": _field(item, r'<div tooltip="date">(.*?)</div>'),
                "tags": [_text(t) for t in re.findall(r'<div fs-list-field="tag">(.*?)</div>', item, re.S)],
            })
    for o in out:
        o["website"] = html.unescape(o["website"].group(1)).strip() if o["website"] else None
    return out


def _round(stage: str | None) -> tuple[str, str | None]:
    s = (stage or "").lower().strip()
    if s.startswith("pre"):
        return "pre_seed", None
    if s.startswith("seed"):
        return "seed", None
    m = re.match(r"series ([a-z])\b", s)
    if m:
        return "venture", m.group(1).upper()
    if s.startswith("later") or s.startswith("growth"):
        return "venture", None
    return "unknown", None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Point Nine",
                 "website": BASE, "type_hint": "vc", "country": "DEU",
                 "city": "Berlin", "ids": {"domain": "pointnine.com"}})
        used: set[str] = set()
        for it in _items():
            key = _slug(it["name"])
            if key in used:
                continue
            used.add(key)
            web = it["website"] or ""
            ids: dict[str, str] = {}
            cb = re.match(r"https?://(?:www\.)?crunchbase\.com/organization/([^/?#]+)", web)
            if cb:
                ids["crunchbase"] = f"/organization/{cb.group(1).lower()}"
            dom = domain(web)
            if dom:
                ids["domain"] = dom
            year = it["year"] if it["year"] and re.fullmatch(r"(19|20)\d\d", it["year"]) else None
            w.write({
                "kind": "company", "key": key, "name": it["name"], "domain": dom,
                "country": P.country(it["country"]), "city": it["city"],
                "category": ", ".join(t for t in it["tags"] if t) or None,
                "ids": ids or None,
            })
            rtype, rcode = _round(it["stage"])
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "date": year, "round_type": rtype, "round_code": rcode})
            status = _STATUS.get((it["status"] or "").lower())
            if status:
                w.write({"kind": "outcome", "company_key": key, "status": status,
                         "as_of": as_of, "basis": "reported", "detail": it["status"]})
        return w.counts
