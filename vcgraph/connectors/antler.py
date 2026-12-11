"""Antler portfolio directory.

Source: the public portfolio page https://www.antler.co/portfolio (an Astro
site with Sanity-hosted images). The page is server-rendered and carries
every listed company (~1,080) as an ``<article class="company_wrap">`` with
``data-*`` filter attributes: Antler's company id, name, country, sectors,
latest round, year (the Antler investment/cohort year), regional fund, and a
"fundraising status". One GET, no API needed.

Status: the fundraising-status label is the only status field. "Company Wind
Down Mode" -> closed; "Company Building Mode", "Actively Fundraising" and
"Preparing to Fundraise" (the company is live) -> operating. Companies with
no label get no outcome. The page has no exit/acquired flag.

Terms: robots.txt only disallows /lists/ and /preview/. The site has no terms
of use page (only /legal/privacy-policy and /legal/fraud-disclaimer, both
silent on automated access).
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from ._portfolio import country, fetched_on, fetched_or_live, get, mark_fetched, raw_dir

SOURCE = "antler"
META = {
    "name": "Antler portfolio",
    "url": "https://www.antler.co/portfolio",
    "license": ("No explicit license; public portfolio page (no terms of use published; "
                "see https://www.antler.co/legal/privacy-policy)"),
    "as_of": fetched_or_live(SOURCE),
}

_PAGE = "https://www.antler.co/portfolio"
_FIRM_KEY = "antler"

_STATUS = {
    "company wind down mode": "closed",
    "company building mode": "operating",
    "actively fundraising": "operating",
    "preparing to fundraise": "operating",
}

_ARTICLE = re.compile(r'<article class="company_wrap"([^>]*)>(.*?)</article>', re.S)
_ATTR = re.compile(r'(data-[a-z_-]+)="([^"]*)"')
_HREF = re.compile(r'<a class="company_visual" href="([^"]*)"')


def fetch(refresh: bool = False) -> None:
    raw = raw_dir(SOURCE)
    out = raw / "portfolio.html"
    if out.exists() and (raw / "_fetched.json").exists() and not refresh:
        return
    body = get(_PAGE)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(out)
    mark_fetched(SOURCE, endpoint=_PAGE)


def parse() -> dict[str, int]:
    page = (raw_dir(SOURCE) / "portfolio.html").read_text(encoding="utf-8")
    as_of = fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write({
            "kind": "firm", "key": _FIRM_KEY, "name": "Antler",
            "website": "https://www.antler.co", "type_hint": "accelerator",
            "country": "SGP", "city": "Singapore", "ids": {"domain": "antler.co"},
        })
        seen: set[str] = set()
        for attrs, inner in _ARTICLE.findall(page):
            a = {k: html.unescape(v).strip() for k, v in _ATTR.findall(attrs)}
            key = a.get("data-ph-capture-attribute-company_id")
            name = a.get("data-ph-capture-attribute-company")
            if not key or not name or key in seen:
                continue
            seen.add(key)
            href = _HREF.search(inner)
            dom = domain(html.unescape(href.group(1))) if href else None
            sectors = [s.strip() for s in a.get("data-filter-sectors", "").split("|") if s.strip()]
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": country(a.get("data-filter-country")),
                "category": "|".join(sectors) or None,
                "ids": {"domain": dom} if dom else None,
            })
            year = a.get("data-filter-year", "")
            w.write({
                "kind": "investment", "firm_key": _FIRM_KEY, "company_key": key,
                "date": year if re.fullmatch(r"(19|20)\d\d", year) else None,
                "round_type": "accelerator",
            })
            label = a.get("data-filter-fundraisingstatus", "")
            status = _STATUS.get(label.lower())
            if status:
                w.write({
                    "kind": "outcome", "company_key": key, "status": status,
                    "as_of": as_of, "basis": "reported", "detail": label,
                })
        return w.counts
