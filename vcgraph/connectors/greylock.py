"""Greylock Partners portfolio, from https://greylock.com/portfolio/.

The page is a Next.js app over a Sanity CMS. Its server-rendered React flight
payload (``self.__next_f.push(...)`` chunks in the HTML) lists every company
(~165) with sector, Greylock's entry stage ("First Partnered": "Seed",
"Series A", ...) and a status: "Active", "Acquired" or "Public". Company pages
(``/portfolio/<slug>/``, ~1 MB each, one request per company) add the website
and HQ through their schema.org JSON-LD; they are cached trimmed to the
``<main>`` element in ``details.json``. No dates.

Status mapping (stated by Greylock, as of the fetch date): Active ->
operating, Acquired -> acquired, Public -> ipo.

Terms and robots: greylock.com has no terms-of-use page (only a privacy
policy). robots.txt allows all paths to generic agents and to Claude-User, and
blocks only training crawlers (ClaudeBot, GPTBot, CCBot, ...). Its
Content-Signal is "search=yes, ai-train=no, use=reference": this data must not
be used to train models.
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

SOURCE = "greylock"
BASE = "https://greylock.com"
URL = BASE + "/portfolio/"
META = {
    "name": "Greylock Partners portfolio",
    "url": URL,
    "license": ("No explicit license; public portfolio page (no terms of use). "
                "robots.txt Content-Signal: ai-train=no, use=reference"),
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "greylock"
_RAW = RAW_DIR / SOURCE

_STATUS = {"active": "operating", "acquired": "acquired", "public": "ipo"}

# HQ strings that P.split_location would misread ("IL" is also Illinois).
_HQ_OVERRIDES = {"tel-aviv, il": ("Tel Aviv", "ISR"), "tel aviv, il": ("Tel Aviv", "ISR"),
                 "ontario, canada": (None, "CAN")}
_CA_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}


def _location(hq: str | None) -> tuple[str | None, str | None]:
    """(city, ISO3) from Greylock's free-text HQ; vague values give (None, None)."""
    if not hq:
        return None, None
    hq = hq.strip()
    if hq.lower() in _HQ_OVERRIDES:
        return _HQ_OVERRIDES[hq.lower()]
    parts = [p.strip() for p in hq.split(",")]
    if len(parts) == 2 and parts[1] in _CA_PROVINCES:
        return parts[0] or None, "CAN"
    city, country = P.split_location(hq)
    if city and re.search(r"&|/|\band\b|remote|distributed|metaverse|area", city, re.I):
        city = None
    return city, country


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
    out: dict[str, dict] = {}
    for row in _flight_rows(_flight_text(page)):
        for d in _dicts_with(row, "firstPartnered"):
            slug = _s(d.get("slug"))
            if slug and _s(d.get("name")) and slug not in out:
                out[slug] = d
    return out


def _trim(page: str) -> str:
    """Keep the company page's <main> (JSON-LD, facts, links)."""
    m = re.search(r"<main\b.*?</main>", page, re.S | re.I)
    h = m.group(0) if m else page
    h = re.sub(r"<script(?![^>]*application/ld\+json)[^>]*>.*?</script>", "", h, flags=re.S | re.I)
    h = re.sub(r"<(style|svg|noscript|template)\b.*?</\1>", "", h, flags=re.S | re.I)
    h = re.sub(r"<(link|meta|img|source|path|input)\b[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    h = re.sub(r'\s(class|style|srcset|sizes|data-[\w-]+)="[^"]*"', "", h)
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
    path = raw / "portfolio.html"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    comps = _companies(body.decode("utf-8", "replace"))
    if not comps:
        raise RuntimeError(f"{SOURCE}: no companies found in {URL}; page layout changed?")

    details_path = raw / "details.json"
    details: dict[str, str | None] = {}
    if details_path.exists() and not refresh:
        details = P.load_json(details_path)
    todo = [s for s in sorted(comps) if s not in details]
    failed: list[str] = []
    try:
        for i, slug in enumerate(todo, 1):
            try:
                details[slug] = _trim(_get_page(f"{URL}{slug}/").decode("utf-8", "replace"))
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
    P.mark_fetched(SOURCE, endpoint=URL, detail_pages=URL + "<slug>/",
                   companies=len(comps), details=len(details))


def _detail_facts(h: str | None, slug: str) -> tuple[str | None, str | None]:
    """(website, HQ) from the company's schema.org Organization JSON-LD."""
    if not h:
        return None, None
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
        try:
            ld = json.loads(m.group(1))
        except ValueError:
            continue
        if not isinstance(ld, dict) or ld.get("@type") != "Organization":
            continue
        if f"/portfolio/{slug}/" not in str(ld.get("@id", "")):
            continue
        url, addr = ld.get("url"), ld.get("address")
        return (url if isinstance(url, str) else None,
                addr if isinstance(addr, str) else None)
    return None, None


def _round(label: str | None) -> tuple[str, str | None]:
    lab = (label or "").strip().lower()
    if lab in ("pre-seed", "pre seed", "preseed"):
        return "pre_seed", None
    if lab == "seed":
        return "seed", None
    m = re.fullmatch(r"series ([a-z])(\+?)", lab)
    if m:
        return "venture", None if m.group(2) else m.group(1).upper()
    if lab == "growth":
        return "venture", None
    return "unknown", None  # "Common Stock", blank


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    comps = _companies((_RAW / "portfolio.html").read_text(encoding="utf-8"))
    details_path = _RAW / "details.json"
    details = P.load_json(details_path) if details_path.exists() else {}
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Greylock Partners",
                 "website": BASE, "type_hint": "vc", "country": "USA",
                 "ids": {"domain": "greylock.com"}})
        for slug, c in comps.items():
            website, hq = _detail_facts(details.get(slug), slug)
            city, country = _location(hq)
            dom = domain(website)
            w.write({"kind": "company", "key": slug, "name": _s(c.get("name")) or slug,
                     "domain": dom, "country": country, "city": city,
                     "category": _s(c.get("domain")),
                     "ids": {"domain": dom} if dom else None})
            rtype, rcode = _round(_s(c.get("firstPartnered")))
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                     "round_type": rtype, "round_code": rcode})
            label = _s(c.get("status"))
            status = _STATUS.get((label or "").lower())
            if status:
                w.write({"kind": "outcome", "company_key": slug, "status": status,
                         "as_of": as_of, "basis": "reported", "detail": label,
                         "url": f"{URL}{slug}/"})
        return w.counts
