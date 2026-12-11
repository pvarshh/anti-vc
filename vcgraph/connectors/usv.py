"""Union Square Ventures portfolio, from https://www.usv.com/portfolio.

The page is a Next.js app over a Sanity CMS. Its server-rendered React flight
payload (``self.__next_f.push(...)`` chunks in the HTML) lists every company
(~260) with website, USV's entry round and year ("Series A, 2013"), a
``currentStage`` and a status note ("Acquired by Yahoo", "NASDAQ: COIN") or
token ticker. One request.

Status mapping (stated by USV, as of the fetch date): currentStage "early" /
"growth" (USV's current companies) -> operating, "acquired" -> acquired,
"public" -> ipo (this includes crypto networks whose token trades publicly,
e.g. Uniswap; the detail keeps the ticker), "inactive" -> closed. No exit
dates.

Terms: usv.com has no terms-of-use page; robots.txt allows the portfolio
(only /studio/, /preview/ and /supertake are disallowed).
"""

from __future__ import annotations

import html
import json
import re
from typing import Any, Iterator

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "usv"
BASE = "https://www.usv.com"
URL = BASE + "/portfolio"
META = {
    "name": "Union Square Ventures portfolio",
    "url": URL,
    "license": "No explicit license; public portfolio page (usv.com has no terms of use)",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "usv"
_RAW = RAW_DIR / SOURCE

_STATUS = {"early": "operating", "growth": "operating", "acquired": "acquired",
           "public": "ipo", "inactive": "closed"}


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
        for d in _dicts_with(row, "currentStage"):
            slug = _s(d.get("slug"))
            if slug and slug not in out:
                out[slug] = d
    return out


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    path = raw / "portfolio.html"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    if not _companies(body.decode("utf-8", "replace")):
        raise RuntimeError(f"{SOURCE}: no companies found in {URL}; page layout changed?")
    P.mark_fetched(SOURCE, endpoint=URL)


def _round(label: str | None) -> tuple[str, str | None]:
    lab = (label or "").strip().lower()
    if lab in ("pre-seed", "pre seed", "preseed"):
        return "pre_seed", None
    if lab == "seed":
        return "seed", None
    m = re.fullmatch(r"series ([a-z])", lab)
    if m:
        return "venture", m.group(1).upper()
    if lab == "growth":
        return "venture", None
    return "unknown", None  # "Token", "Common", "Incubation", blank


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    comps = _companies((_RAW / "portfolio.html").read_text(encoding="utf-8"))
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Union Square Ventures",
                 "website": BASE, "type_hint": "vc", "country": "USA",
                 "city": "New York", "ids": {"domain": "usv.com"}})
        for slug, c in comps.items():
            dom = domain(_s(c.get("website")))
            w.write({"kind": "company", "key": slug, "name": _s(c.get("name")) or slug,
                     "domain": dom, "ids": {"domain": dom} if dom else None})
            year = c.get("investmentYear")
            rtype, rcode = _round(_s(c.get("investmentRound")))
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                     "date": str(year) if isinstance(year, int) and 1900 < year < 2100 else None,
                     "round_type": rtype, "round_code": rcode})
            stage = (_s(c.get("currentStage")) or "").lower()
            status = _STATUS.get(stage)
            if status:
                note = _s(c.get("statusNote"))
                ticker = _s(c.get("tokenTicker"))
                if status == "operating":
                    detail = f"current ({stage})"
                else:
                    detail = stage + (f": {note}" if note else "") + (f"; token {ticker}" if ticker and ticker != note else "")
                w.write({"kind": "outcome", "company_key": slug, "status": status,
                         "as_of": as_of, "basis": "reported", "detail": detail[:200],
                         "url": f"{URL}/company/{slug}"})
        return w.counts
