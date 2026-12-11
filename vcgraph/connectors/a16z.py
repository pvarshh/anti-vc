"""Andreessen Horowitz (a16z) portfolio, from https://a16z.com/portfolio/.

The WordPress page embeds its whole company list (~900) as JSON in the
``data-companies`` attribute of the portfolio grid, so one request is enough.
Each entry has the a16z company slug, website, a16z's first funding date
(``initial_a16z_date_funded``), the stage at first investment (``stgi_seed`` /
``stgi_venture`` / ``stgi_growth`` tags), focus areas, year founded (sometimes)
and a status:

* ``website_current_status`` "Active" / "Exits" (the page's Status filter),
* exit type in ``stages`` ("M&A", "IPO", "SPAC", "DPO", "EXIT"), and a label
  such as "Acquired By: Google" or "IPO: ABNB" with ``acquirer`` /
  ``ticker_symbol``; ``exit_date`` (a year) is rarely filled.

Status mapping (stated by a16z, as of the fetch date): an acquisition label /
M&A exit -> acquired; IPO / SPAC / DPO -> ipo; "Exits" or "EXIT" with no type
-> acquired (exited); otherwise "Active" -> operating. Entries with no status
get no outcome. a16z notes the list omits investments whose issuer has not
agreed to disclosure (and some crypto assets), so it is not complete.

Terms: robots.txt allows everything. The terms of use
(https://a16z.com/terms-of-use/) say nothing about automated access; they say
site content "should not be used, modified, or reproduced" without consent.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "a16z"
BASE = "https://a16z.com"
URL = BASE + "/portfolio/"
META = {
    "name": "Andreessen Horowitz (a16z) portfolio",
    "url": URL,
    "license": ("No explicit license; public portfolio page (terms of use at "
                "https://a16z.com/terms-of-use/ restrict reuse of site content)"),
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "a16z"
_RAW = RAW_DIR / SOURCE
_PAGE = _RAW / "portfolio.html"

_ATTR = re.compile(r'data-companies="([^"]*)"')
_EXIT_IPO = ("IPO", "SPAC", "DPO")
_STAGES = ("seed", "venture", "growth")  # a16z stage-at-investment tags, earliest first
# a16z "Growth" is its late-stage venture fund, not buyout/growth equity.
_ROUND = {"seed": "seed", "venture": "venture", "growth": "venture"}
_NOT_CATEGORIES = {"seed", "growth", "venture", ""}


def fetch(refresh: bool = False) -> None:
    if _PAGE.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = P.get(URL)
    if not _ATTR.search(body.decode("utf-8", "replace")):
        raise RuntimeError(f"{URL}: no data-companies attribute; page layout changed")
    _RAW.mkdir(parents=True, exist_ok=True)
    tmp = _PAGE.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(_PAGE)
    P.mark_fetched(SOURCE, endpoint=URL)


def _companies() -> list[dict[str, Any]]:
    m = _ATTR.search(_PAGE.read_text(encoding="utf-8", errors="replace"))
    if not m:
        raise RuntimeError(f"{_PAGE}: no data-companies attribute")
    return json.loads(html.unescape(m.group(1)))


def _s(v: Any) -> str:
    return html.unescape(v).strip() if isinstance(v, str) else ""


def _date(v: Any) -> str | None:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", _s(v))
    if not m or not 1990 <= int(m.group(1)) <= 2100:
        return None
    return m.group(0)


def _year(v: Any) -> int | None:
    s = _s(v)
    return int(s) if re.fullmatch(r"\d{4}", s) and 1800 <= int(s) <= 2100 else None


def _key(c: dict[str, Any]) -> str:
    slug = _s(c.get("permalink")).rstrip("/").rsplit("/", 1)[-1]
    return slug or str(c["id"])


def _first_stage(c: dict[str, Any]) -> str | None:
    tags = {t.lower() for t in c.get("tags") or [] if isinstance(t, str)}
    for s in _STAGES:
        if f"stgi_{s}" in tags:
            return s
    stages = {s.lower() for s in c.get("stages") or [] if isinstance(s, str)}
    for s in _STAGES:
        if s in stages:
            return s
    return None


def _outcome(c: dict[str, Any]) -> tuple[str, str] | None:
    """(status, detail) as stated by a16z, or None."""
    st = _s(c.get("website_current_status")) or _s(c.get("status"))
    label = _s(c.get("title"))
    exits = [s.upper() for s in c.get("stages") or []
             if isinstance(s, str) and s.upper() in ("M&A", "EXIT", *_EXIT_IPO)]
    detail = "; ".join(x for x in (st, label or "/".join(exits)) if x)[:120]
    low = label.lower()
    if low.startswith("acquired") or "M&A" in exits or _s(c.get("acquirer")):
        return "acquired", detail
    if low.startswith(tuple(e.lower() for e in _EXIT_IPO)) or any(e in exits for e in _EXIT_IPO):
        return "ipo", detail
    if "EXIT" in exits or "exits" in st.lower():
        return "acquired", detail  # exited; a16z gives no exit type
    if st.lower() == "active":
        return "operating", detail
    return None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Andreessen Horowitz",
                 "website": BASE, "type_hint": "vc", "country": "USA",
                 "city": "Menlo Park", "founded": 2009, "ids": {"domain": "a16z.com"}})
        seen: set[str] = set()
        for c in _companies():
            key = _key(c)
            name = _s(c.get("display_name")) or _s(c.get("name")) or _s(c.get("post_title"))
            if not name or key in seen:
                continue
            seen.add(key)
            dom = domain(_s(c.get("company_url")) or _s(c.get("url")) or _s(c.get("external_url")))
            cats = [_s(a) for a in c.get("focus_areas") or []]
            cats = [a for a in cats if a.lower() not in _NOT_CATEGORIES]
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "category": "; ".join(dict.fromkeys(cats)) or None,
                "founded": _year(c.get("year_founded")),
                "ids": {"domain": dom} if dom else None,
            })
            stage = _first_stage(c)
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                "date": _date(c.get("initial_a16z_date_funded")),
                "round_type": _ROUND.get(stage or "", "unknown"),
            })
            out = _outcome(c)
            if out:
                status, detail = out
                w.write({
                    "kind": "outcome", "company_key": key, "status": status,
                    "as_of": as_of, "basis": "reported", "detail": detail or None,
                    "date": str(_year(c.get("exit_date"))) if status != "operating"
                    and _year(c.get("exit_date")) else None,
                    "url": _s(c.get("permalink")) or None,
                })
        return w.counts
