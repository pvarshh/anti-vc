"""GV (formerly Google Ventures) portfolio, from https://www.gv.com/portfolio.

The page is a Nuxt app over a Sanity CMS. Its server-rendered ``__NUXT_DATA__``
payload (devalue-encoded JSON) holds every listed company (~650) with name,
website, sector and an ``acquiredBy`` exit note, e.g. "Acquired by Google,
2014", "NASDAQ: GTLB" or "NASDAQ: ARMO<br>Acquired by Eli Lilly, 2018". Exited
companies are also starred ("Name *"). No investment dates or rounds, and no
per-company pages. One request.

Status mapping (stated by GV, as of the fetch date): an exit note naming an
acquisition ("Acquired by ...", "Acquired in 2017", or another buyer as in
"GI Partners and TA Associates, 2025" -- the field is GV's "acquired by") ->
acquired, with the year as the date when given; a stock-exchange ticker
without an acquisition -> ipo. Companies without an exit note get no outcome:
GV does not label them as current.

Terms: gv.com has no terms-of-use page (only a privacy policy PDF), and its
robots.txt and llms.txt welcome AI agents.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "gv"
BASE = "https://www.gv.com"
URL = BASE + "/portfolio"
META = {
    "name": "GV portfolio",
    "url": URL,
    "license": "No explicit license; public portfolio page (gv.com has no terms of use)",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "gv"
_RAW = RAW_DIR / SOURCE

_EXCHANGE = re.compile(r"\b(NASDAQ|NYSE|AMEX|NYSEARCA|LSE|LON|TSX|ASX|HKEX|SIX|AMS|ETR|EPA|TYO|KRX|OTC)\s*:", re.I)
_ACQUIRED = re.compile(r"\bac(q)?uired\s+(by|in)\b", re.I)


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    path = raw / "portfolio.html"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    if not _payload(body.decode("utf-8", "replace"))[0]:
        raise RuntimeError(f"{SOURCE}: no companies found in {URL}; page layout changed?")
    P.mark_fetched(SOURCE, endpoint=URL)


def _unflatten(arr: list) -> Any:
    """Decode Nuxt's devalue format: values are indexes into ``arr``."""
    cache: dict[int, Any] = {}

    def h(i: Any) -> Any:
        if not isinstance(i, int) or i < 0:
            return None  # -1 undefined, -2 hole, -3 NaN, ...
        if i in cache:
            return cache[i]
        v = arr[i]
        if isinstance(v, list):
            if v and isinstance(v[0], str):
                tag = v[0]
                if tag in ("Date", "BigInt", "RegExp"):
                    cache[i] = v[1] if len(v) > 1 else None
                    return cache[i]
                if tag in ("EmptyRef", "EmptyShallowRef"):
                    cache[i] = None
                    return None
                if tag in ("Reactive", "ShallowReactive", "Ref", "ShallowRef", "Object", "NuxtError"):
                    cache[i] = None
                    cache[i] = h(v[1]) if len(v) > 1 else None
                    return cache[i]
                if tag == "Set":
                    out: Any = []
                    cache[i] = out
                    out.extend(h(x) for x in v[1:])
                    return out
                if tag in ("Map", "null"):
                    out = {}
                    cache[i] = out
                    for k in range(1, len(v) - 1, 2):
                        key = h(v[k]) if tag == "Map" else v[k]
                        out[key if isinstance(key, str) else json.dumps(key)] = h(v[k + 1])
                    return out
            out = []
            cache[i] = out
            out.extend(h(x) for x in v)
            return out
        if isinstance(v, dict):
            out = {}
            cache[i] = out
            for k, x in v.items():
                out[k] = h(x)
            return out
        cache[i] = v
        return v

    return h(0)


def _payload(page: str) -> tuple[list[dict], dict[str, str]]:
    """(company docs, sector id -> title) from the page's __NUXT_DATA__."""
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        return [], {}
    data = _unflatten(json.loads(m.group(1)))
    companies: list[dict] = []
    sectors: dict[str, str] = {}
    for key, block in ((data or {}).get("data") or {}).items():
        items = block.get("items") if isinstance(block, dict) else None
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            if it.get("_type") == "company" and it.get("_id"):
                companies.append(it)
            elif it.get("_type") == "sector" and it.get("_id"):
                sectors[it["_id"]] = it.get("title") or ""
    seen: set[str] = set()
    unique = [c for c in companies if not (c["_id"] in seen or seen.add(c["_id"]))]
    return unique, sectors


def _text(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    v = re.sub(r"<br\s*/?>", "; ", v, flags=re.I)
    v = html.unescape(re.sub(r"<[^>]+>", " ", v))
    v = re.sub(r"\s+", " ", v).strip(" ;")
    return v or None


def _outcome(note: str | None) -> tuple[str, str | None] | None:
    """(status, year) from GV's exit note."""
    if not note:
        return None
    years = re.findall(r"\b(?:19|20)\d\d\b", note)
    if _ACQUIRED.search(note):
        return "acquired", years[-1] if years else None
    if _EXCHANGE.search(note):
        return "ipo", None
    # Any other note names the buyer (the CMS field is "acquiredBy").
    return "acquired", years[-1] if years else None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    companies, sectors = _payload((_RAW / "portfolio.html").read_text(encoding="utf-8"))
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "GV", "website": BASE,
                 "type_hint": "corporate_vc", "country": "USA", "founded": 2009,
                 "ids": {"domain": "gv.com"}})
        for c in companies:
            key = c["_id"]
            name = (_text(c.get("name")) or "").rstrip("* ").strip() or key
            dom = domain(c.get("website") if isinstance(c.get("website"), str) else None)
            cats = []
            for f in ("sector", "secondarySector"):
                ref = c.get(f)
                title = sectors.get(ref.get("_ref")) if isinstance(ref, dict) else None
                if title and title not in cats:
                    cats.append(title)
            w.write({"kind": "company", "key": key, "name": name, "domain": dom,
                     "category": "|".join(cats) or None,
                     "ids": {"domain": dom} if dom else None})
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "round_type": "unknown"})
            note = _text(c.get("acquiredBy"))
            out = _outcome(note)
            if out:
                w.write({"kind": "outcome", "company_key": key, "status": out[0],
                         "as_of": as_of, "date": out[1], "basis": "reported",
                         "detail": note[:200]})
        return w.counts
