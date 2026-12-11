"""Seedcamp portfolio ("Our Companies").

Source: the public page https://seedcamp.com/our-companies/ (WordPress). The
companies are not a WordPress post type (``/wp-json/wp/v2/types`` lists only
posts and pages), so the server-rendered list is parsed: each
``company__item`` carries the name, website, "Year of Investment", a one-line
description and sector classes (labels taken from the page's filter buttons).
One GET.

Status: none. The page lists current and past companies without any status,
exit or closure marker, so no outcome records are written.

Terms: robots.txt allows everything. Seedcamp publishes no terms of use; its
privacy policy (https://seedcamp.com/privacy-policy/) is silent on automated
access.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from ._portfolio import fetched_or_live, get, mark_fetched, raw_dir

SOURCE = "seedcamp"
META = {
    "name": "Seedcamp portfolio",
    "url": "https://seedcamp.com/our-companies/",
    "license": ("No explicit license; public portfolio page (no terms of use published; "
                "see https://seedcamp.com/privacy-policy/)"),
    "as_of": fetched_or_live(SOURCE),
}

_PAGE = "https://seedcamp.com/our-companies/"
_FIRM_KEY = "seedcamp"

_ITEM = re.compile(r'<div class="company__item mix([^"]*)"')
_SECTOR = re.compile(r'data-toggle="\.([a-z0-9-]+)"[^>]*>([^<]+)<')


def fetch(refresh: bool = False) -> None:
    raw = raw_dir(SOURCE)
    out = raw / "our-companies.html"
    if out.exists() and (raw / "_fetched.json").exists() and not refresh:
        return
    body = get(_PAGE)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(out)
    mark_fetched(SOURCE, endpoint=_PAGE)


def _text(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def parse() -> dict[str, int]:
    page = (raw_dir(SOURCE) / "our-companies.html").read_text(encoding="utf-8")
    sectors = {k: html.unescape(v).strip() for k, v in _SECTOR.findall(page)}
    with StagingWriter(SOURCE) as w:
        w.write({
            "kind": "firm", "key": _FIRM_KEY, "name": "Seedcamp",
            "website": "https://seedcamp.com", "type_hint": "vc",
            "country": "GBR", "city": "London", "ids": {"domain": "seedcamp.com"},
        })
        seen: set[str] = set()
        starts = [m for m in _ITEM.finditer(page)]
        for i, m in enumerate(starts):
            end = starts[i + 1].start() if i + 1 < len(starts) else len(page)
            item = page[m.end():end]
            name_m = re.search(r'company__item__name[^>]*>(.*?)<i', item, re.S)
            if not name_m:
                continue
            name = _text(name_m.group(1))
            if not name:
                continue
            href = re.search(r'href="([^"]*)"', item)
            dom = domain(html.unescape(href.group(1))) if href else None
            key = _slug(name) or (dom or "")
            if key in seen:
                key = f"{key}-{dom}" if dom else f"{key}-{i}"
            if key in seen:
                continue
            seen.add(key)
            cats = [sectors.get(c, c) for c in m.group(1).split() if c]
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "category": "|".join(cats) or None,
                "ids": {"domain": dom} if dom else None,
            })
            year_m = re.search(r'company__item__year[^>]*>(.*?)</h6>', item, re.S)
            year = _text(year_m.group(1)) if year_m else ""
            w.write({
                "kind": "investment", "firm_key": _FIRM_KEY, "company_key": key,
                "date": year if re.fullmatch(r"(19|20)\d\d", year) else None,
                "round_type": "seed",
            })
        return w.counts
