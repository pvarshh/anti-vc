"""NEA (New Enterprise Associates) portfolio, from https://www.nea.com/portfolio.

The portfolio page is a Next.js app (content from a Statamic CMS). Its
server-rendered React flight payload (``self.__next_f.push(...)`` chunks in the
HTML) carries every listed company (~920) with a stage ("Seed", "Early",
"Growth", "Public/PIPES") and a status value: "Private", "Acquired",
"IPO/Public", "IPO/Acquired" or "Unset", plus a free-text status line such as
"Acquired by Cisco Systems" or "NASDAQ: NET". No exit dates.

Company pages (``/portfolio/<slug>``) add the website and the "First
Invested" year. To keep the request count modest only companies without an
exit status (Private / Unset, ~430) get a detail request; those pages are
cached trimmed (scripts, styles, attributes and footer removed) in
``details.json``. Exited companies therefore have no domain or investment
year here.

Status mapping (stated by NEA, as of the fetch date): Private -> operating,
Acquired and IPO/Acquired -> acquired, IPO/Public -> ipo. "Unset" companies
get an outcome only when their status line is itself one of those labels.

Terms: https://www.nea.com/terms-conditions says nothing about automated
access; it forbids copying site material for commercial use or republishing
the site's contents. robots.txt allows all agents and paths.
"""

from __future__ import annotations

import html
import http.client
import json
import re
import time
import urllib.error
from typing import Any, Iterator

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "nea"
BASE = "https://www.nea.com"
URL = BASE + "/portfolio"
TERMS = BASE + "/terms-conditions"
META = {
    "name": "NEA (New Enterprise Associates) portfolio",
    "url": URL,
    "license": f"No explicit license; public portfolio page (see {TERMS})",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "nea"
_RAW = RAW_DIR / SOURCE
# Detail pages are fetched only for companies with these status values.
_DETAIL_FOR = {"private", "default"}

_STATUS = {"private": "operating", "acquired": "acquired", "ipo": "ipo",
           "ipo-acquired": "acquired"}
_LABELS = {"private": "private", "acquired": "acquired", "ipo/public": "ipo",
           "ipo/acquired": "ipo-acquired"}
_STAGES = {"seed": ("seed", None), "early": ("venture", None),
           "growth": ("venture", None), "public": ("post_ipo_equity", None),
           "public/pipes": ("post_ipo_equity", None)}


# --- Next.js flight payload --------------------------------------------------

def _flight_text(page: str) -> str:
    return "".join(json.loads('"' + m.group(1) + '"') for m in re.finditer(
        r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', page, re.S))


_ROW = re.compile(rb"([0-9a-f]*):")


def _flight_rows(flight: str) -> Iterator[Any]:
    """JSON rows of a React flight stream ('<hex id>:<json>\\n', 'T' rows are text)."""
    b = flight.encode("utf-8")
    i, n = 0, len(b)
    while i < n:
        m = _ROW.match(b, i)
        if not m:
            j = b.find(b"\n", i)
            if j < 0:
                break
            i = j + 1
            continue
        i = m.end()
        if b[i:i + 1] == b"T":  # text row: T<hex byte length>,<text>
            c = b.find(b",", i)
            try:
                i = c + 1 + int(b[i + 1:c], 16)
                continue
            except ValueError:
                pass
        j = b.find(b"\n", i)
        j = n if j < 0 else j
        line, i = b[i:j], j + 1
        if line[:1] in (b"[", b"{"):
            try:
                yield json.loads(line)
            except ValueError:
                pass


def _dicts_with(obj: Any, key: str) -> Iterator[dict]:
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            if key in o:
                yield o
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)


def _s(v: Any) -> str | None:
    """Flight string value: '$$x' is a literal '$x'; other '$...' are references."""
    if not isinstance(v, str):
        return None
    if v.startswith("$"):
        if not v.startswith("$$"):
            return None
        v = v[1:]
    v = html.unescape(v).strip()
    return v or None


# --- source specifics --------------------------------------------------------

def _companies(page: str) -> dict[str, dict]:
    """slug -> company object (merged across the page's duplicate listings)."""
    out: dict[str, dict] = {}
    for row in _flight_rows(_flight_text(page)):
        for d in _dicts_with(row, "company_status_value"):
            url = _s(d.get("url")) or ""
            if not url.startswith("/portfolio/"):
                continue
            merged = out.setdefault(url.rstrip("/").rsplit("/", 1)[-1], {})
            for k, v in d.items():
                if v not in (None, "", [], {}) and not merged.get(k):
                    merged[k] = v
    return out


def _status_value(c: dict) -> str | None:
    return _s((c.get("company_status_value") or {}).get("value"))


def _trim(page: str) -> str:
    """Keep what parse() reads from a company page: JSON-LD and body markup."""
    h = re.sub(r"<script(?![^>]*application/ld\+json)[^>]*>.*?</script>", "", page, flags=re.S | re.I)
    h = re.sub(r"<(style|svg|noscript|template|head)\b.*?</\1>", "", h, flags=re.S | re.I)
    h = re.sub(r"<(link|meta|img|source|path|input)\b[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    h = re.sub(r'\s(class|style|srcset|sizes|data-[\w-]+)="[^"]*"', "", h)
    h = re.sub(r"<footer\b.*", "", h, flags=re.S | re.I)
    return re.sub(r"\s+", " ", h).strip()


# Errors worth retrying later (vcgraph.http retries only URLError/timeouts).
_TRANSIENT = (ConnectionError, TimeoutError, http.client.HTTPException, urllib.error.URLError)


def _get_page(url: str) -> bytes:
    """P.get with two extra tries for dropped connections."""
    for attempt in range(3):
        try:
            return P.get(url)
        except urllib.error.HTTPError:
            raise
        except _TRANSIENT:
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    page_path = raw / "portfolio.html"
    if not refresh and page_path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    tmp = page_path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(page_path)
    comps = _companies(body.decode("utf-8", "replace"))
    if not comps:
        raise RuntimeError(f"{SOURCE}: no companies found in {URL}; page layout changed?")

    details_path = raw / "details.json"
    details: dict[str, str | None] = {}
    if details_path.exists() and not refresh:
        details = P.load_json(details_path)
    todo = [s for s, c in sorted(comps.items())
            if _status_value(c) in _DETAIL_FOR and s not in details]
    failed: list[str] = []
    try:
        for i, slug in enumerate(todo, 1):
            try:
                details[slug] = _trim(_get_page(f"{URL}/{slug}").decode("utf-8", "replace"))
            except urllib.error.HTTPError as e:
                if e.code not in (404, 410):
                    failed.append(f"{slug}: HTTP {e.code}")
                    continue
                details[slug] = None
            except _TRANSIENT as e:
                failed.append(f"{slug}: {e!r}")
                continue
            if i % 25 == 0:
                P.save_json(details_path, details)
    finally:
        P.save_json(details_path, details)
    if failed:
        raise RuntimeError(f"{SOURCE}: {len(failed)} company pages failed (e.g. {failed[0]}); "
                           "run fetch again to resume")
    P.mark_fetched(SOURCE, endpoint=URL, detail_pages=URL + "/<slug>",
                   companies=len(comps), details=len(details))


def _detail_facts(h: str | None) -> tuple[str | None, str | None]:
    """(website, first-invested year) from a trimmed company page."""
    if not h:
        return None, None
    website = None
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
        try:
            ld = json.loads(m.group(1))
        except ValueError:
            continue
        url = ld.get("url") if isinstance(ld, dict) and ld.get("@type") == "Organization" else None
        if isinstance(url, str) and "nea.com" not in url:
            website = url
    if not website:
        m = re.search(r'<div>Website</div>\s*<a[^>]*href="([^"]+)"', h)
        website = html.unescape(m.group(1)) if m else None
    m = re.search(r"<div>First Invested</div>\s*<div>\s*<div>\s*(\d{4})\s*</div>", h)
    return website, (m.group(1) if m else None)


def _outcome(c: dict) -> tuple[str, str] | None:
    sv = c.get("company_status_value") or {}
    value, label = _s(sv.get("value")), _s(sv.get("label"))
    lines = [x for x in (_s(c.get("company_status")), _s(c.get("company_status_line_two"))) if x]
    if value not in _STATUS:
        # "Unset": only trust a status line that is itself a status label.
        if lines and lines[0].lower() in _LABELS:
            label = lines.pop(0)
            value = _LABELS[label.lower()]
        elif lines and lines[0].lower().startswith("acquired by"):
            value, label = "acquired", "Acquired"
        else:
            return None
    detail = label or value
    if lines:
        detail += ": " + "; ".join(lines)
    return _STATUS[value], detail[:200]


def _year(v: Any) -> str | None:
    v = _s(v) if isinstance(v, str) else (str(v) if isinstance(v, int) else None)
    return v if v and re.fullmatch(r"(19|20)\d\d", v) else None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    comps = _companies((_RAW / "portfolio.html").read_text(encoding="utf-8"))
    details_path = _RAW / "details.json"
    details = P.load_json(details_path) if details_path.exists() else {}
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "New Enterprise Associates",
                 "website": BASE, "type_hint": "vc", "country": "USA",
                 "ids": {"domain": "nea.com"}})
        for slug, c in comps.items():
            website, invested = _detail_facts(details.get(slug))
            dom = domain(website)
            cats = [_s(x.get("title")) for x in c.get("company_category") or [] if isinstance(x, dict)]
            w.write({
                "kind": "company", "key": slug, "name": _s(c.get("title")) or slug,
                "domain": dom, "category": "|".join(x for x in cats if x) or None,
                "ids": {"domain": dom} if dom else None,
            })
            stage = _s((c.get("company_stage") or {}).get("label")) or ""
            rtype, rcode = _STAGES.get(stage.lower(), ("unknown", None))
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                "date": _year(c.get("first_invested")) or invested,
                "round_type": rtype, "round_code": rcode,
            })
            out = _outcome(c)
            if out:
                w.write({
                    "kind": "outcome", "company_key": slug, "status": out[0],
                    "as_of": as_of, "basis": "reported", "detail": out[1],
                    "url": f"{URL}/{slug}",
                })
        return w.counts
