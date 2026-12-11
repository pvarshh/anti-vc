"""Northzone portfolio, from https://northzone.com/portfolio.

Northzone publishes its portfolio
as a Webflow CMS list (100 companies per page, ``?<id>_page=N``). Each list
entry has the company slug, name, partnered stage and a status. Each company
page (``/portfolio/<slug>``, ~150 requests) adds the website, category,
location (country), founding year and the year Northzone partnered.

Status (stated by Northzone, as of the fetch date): "Active" -> operating,
"Acquired" -> acquired, "IPO" -> ipo. The page does not list companies that
were shut down as such, so there are no "closed" outcomes here.

Stage: "Early" / "Growth" are both venture rounds (Northzone's growth deals are
late-stage venture, not buyouts), so they map to round_type "venture" with no
series letter; the partnered year is the investment date.

Terms: robots.txt only lists a sitemap (nothing disallowed). The legal page
(https://northzone.com/legal) carries no terms of use or restriction on
automated access. Raw pages are cached gzip-compressed.
"""

from __future__ import annotations

import gzip
import html
import http.client
import re
import time
import urllib.error
from pathlib import Path

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "northzone"
BASE = "https://northzone.com"
URL = BASE + "/portfolio"
META = {
    "name": "Northzone portfolio",
    "url": URL,
    "license": ("No explicit license; public portfolio page (legal notice at "
                "https://northzone.com/legal has no terms of use)"),
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "northzone"
_RAW = RAW_DIR / SOURCE
_LIST = _RAW / "list"
_COMPANIES = _RAW / "companies"

_STATUS = {"active": "operating", "acquired": "acquired", "ipo": "ipo",
           "exited": "acquired", "exit": "acquired", "closed": "closed",
           "inactive": "closed"}
_ROUND = {"pre-seed": "pre_seed", "seed": "seed", "early": "venture",
          "growth": "venture"}

_NEXT = re.compile(r'href="(\?[^"]*_page=\d+)"[^>]*class="w-pagination-next')
_SLUG = re.compile(r'href="/portfolio/([a-z0-9][a-z0-9-]*)"')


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


def _list_pages() -> list[Path]:
    return sorted(_LIST.glob("page*.html.gz"), key=lambda p: int(re.sub(r"\D", "", p.name)))


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _LIST.glob("page*.html.gz"):
        old.unlink()
    url: str | None = URL
    n = 0
    slugs: list[str] = []
    while url and n < 30:
        n += 1
        body = _get(url)
        _save(_LIST / f"page{n}.html.gz", body)
        page = body.decode("utf-8", "replace")
        for s in _SLUG.findall(page):
            if s not in slugs:
                slugs.append(s)
        m = _NEXT.search(page)
        url = URL + html.unescape(m.group(1)) if m else None
    missing = []
    for slug in slugs:
        try:
            _save(_COMPANIES / f"{slug}.html.gz", _get(f"{URL}/{slug}"))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            missing.append(slug)
    P.mark_fetched(SOURCE, endpoint=URL, list_pages=n, companies=len(slugs),
                   missing=missing)


def _list_entries() -> dict[str, dict]:
    """slug -> {name, status, stage} from the list pages (fallback data)."""
    out: dict[str, dict] = {}
    for path in _list_pages():
        page = _load(path)
        for item in re.split(r'role="listitem" class="(?:filter5_list-item|filters5_company-list-item) w-dyn-item"', page)[1:]:
            m = _SLUG.search(item)
            if not m:
                continue
            e = out.setdefault(m.group(1), {})
            for field in ("name", "status", "stage"):
                v = re.search(r'fs-cmsfilter-field="' + field + r'"[^>]*>([^<]*)<', item)
                if v and v.group(1).strip() and field not in e:
                    e[field] = html.unescape(v.group(1)).strip()
    return out


def _detail(page: str) -> dict:
    d: dict = {}
    m = re.search(r'<h1 class="heading-style-h1">(.*?)</h1>', page, re.S)
    if m:
        d["name"] = _text(m.group(1))
    d["tags"] = [html.unescape(t).strip() for t in re.findall(
        r'<div class="company20_tag"><div class="label-chips-medium">([^<]*)</div>', page)]
    a, b = page.find("company20_info-list"), page.find("company20_investors")
    info = page[a:b] if a >= 0 and b > a else ""
    for blk in info.split('class="company20_info-item"')[1:]:
        lab = re.search(r'text-color-tertiary">([^<]*)</div>', blk)
        vals = [html.unescape(v).strip() for v in
                re.findall(r'<div class="label-medium">([^<]*)</div>', blk) if v.strip()]
        if lab:
            d[html.unescape(lab.group(1)).strip().lower()] = vals
    m = re.search(r'<a href="([^"]+)"[^>]*><div>company website</div>', page)
    if m:
        d["website"] = html.unescape(m.group(1)).strip()
    return d


def _year(vals: list[str] | None) -> int | None:
    for v in vals or []:
        if re.fullmatch(r"(19|20)\d\d", v.strip()):
            return int(v)
    return None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    entries = _list_entries()
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Northzone",
                 "website": "https://northzone.com", "type_hint": "vc",
                 "ids": {"domain": "northzone.com"}})
        for slug, e in sorted(entries.items()):
            path = _COMPANIES / f"{slug}.html.gz"
            d = _detail(_load(path)) if path.exists() else {"tags": []}
            name = d.get("name") or e.get("name")
            if not name:
                continue
            status_label = next((t for t in d["tags"] if t.lower() in _STATUS), None) or e.get("status")
            stage = next((t for t in d["tags"] if t.lower() in _ROUND), None) or e.get("stage")
            dom = domain(d.get("website"))
            locs = d.get("location") or []
            w.write({
                "kind": "company", "key": slug, "name": name, "domain": dom,
                "country": P.country(locs[0]) if locs else None,
                "category": ", ".join(d.get("category") or []) or None,
                "founded": _year(d.get("founded")),
                "ids": {"domain": dom} if dom else None,
            })
            partnered = _year(d.get("partnered"))
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                "date": str(partnered) if partnered else None,
                "round_type": _ROUND.get((stage or "").lower(), "unknown"),
            })
            status = _STATUS.get((status_label or "").lower())
            if status:
                w.write({"kind": "outcome", "company_key": slug, "status": status,
                         "as_of": as_of, "basis": "reported", "detail": status_label,
                         "url": f"{URL}/{slug}"})
        return w.counts
