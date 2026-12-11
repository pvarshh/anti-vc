"""Spark Capital portfolio, from https://www.sparkcapital.com/companies.

A Webflow page, one request. Its CMS collection lists the companies Spark
shows publicly (~45, repeated under sector tabs; Spark does not publish its
whole portfolio) with name, description, website and an exit line for exited
ones: "Acquired by Facebook in 2014", "NYSE: SNAP in 2017". The items carry no
CMS id or slug in the markup, so the key is a slug of the name. No rounds or
investment dates.

Status mapping (stated by Spark, as of the fetch date): "Acquired by X in
YYYY" -> acquired, "<EXCHANGE>: <TICKER> in YYYY" -> ipo, with the year as
the date. Companies without an exit line get no outcome: Spark does not label
them as current.

Terms: https://www.sparkcapital.com/terms-policies says nothing about
automated access; it limits site content to "internal business purposes" and
prohibits commercial use such as resale to third parties. robots.txt is empty.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "sparkcapital"
BASE = "https://www.sparkcapital.com"
URL = BASE + "/companies"
TERMS = BASE + "/terms-policies"
META = {
    "name": "Spark Capital portfolio",
    "url": URL,
    "license": (f"No explicit license; public portfolio page (see {TERMS}: "
                "internal business use, no commercial resale)"),
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "sparkcapital"
_RAW = RAW_DIR / SOURCE

_ITEM_SPLIT = re.compile(r'<div[^>]*role="listitem"[^>]*class="[^"]*\bw-dyn-item\b[^"]*"[^>]*>')
_EXCHANGE = re.compile(r"^[A-Z]{2,8}\s*:\s*\S+")


def _text(fragment: str | None) -> str | None:
    if fragment is None:
        return None
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()
    return t or None


def _items(page: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for chunk in _ITEM_SPLIT.split(page)[1:]:
        name = _text((re.search(r"<h3[^>]*>(.*?)</h3>", chunk, re.S) or [None, None])[1])
        if not name:
            continue
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        exit_m = re.search(r'<div class="acquisition-spec([^"]*)"[^>]*>(.*?)</div>', chunk, re.S)
        exit_line = None
        if exit_m and "w-condition-invisible" not in exit_m.group(1):
            exit_line = _text(exit_m.group(2))
        site = re.search(r'<div class="website-link[^"]*"[^>]*>\s*<a[^>]*href="([^"]+)"', chunk)
        item = out.setdefault(key, {"name": name, "website": None, "exit": None})
        item["website"] = item["website"] or (html.unescape(site.group(1)) if site else None)
        item["exit"] = item["exit"] or exit_line
    return out


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    path = raw / "companies.html"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    if not _items(body.decode("utf-8", "replace")):
        raise RuntimeError(f"{SOURCE}: no companies found in {URL}; page layout changed?")
    tmp = path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    P.mark_fetched(SOURCE, endpoint=URL)


def _outcome(line: str | None) -> tuple[str, str | None] | None:
    if not line:
        return None
    years = re.findall(r"\b(?:19|20)\d\d\b", line)
    year = years[-1] if years else None
    if re.match(r"acquired\b", line, re.I):
        return "acquired", year
    if _EXCHANGE.match(line):
        return "ipo", year
    return None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    items = _items((_RAW / "companies.html").read_text(encoding="utf-8"))
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Spark Capital", "website": BASE,
                 "type_hint": "vc", "country": "USA", "city": "Boston",
                 "ids": {"domain": "sparkcapital.com"}})
        for key, c in items.items():
            dom = domain(c["website"])
            w.write({"kind": "company", "key": key, "name": c["name"], "domain": dom,
                     "ids": {"domain": dom} if dom else None})
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
            out = _outcome(c["exit"])
            if out:
                w.write({"kind": "outcome", "company_key": key, "status": out[0],
                         "as_of": as_of, "date": out[1], "basis": "reported",
                         "detail": c["exit"][:200]})
        return w.counts
