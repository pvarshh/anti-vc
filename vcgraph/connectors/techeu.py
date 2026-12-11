"""Tech.eu Funding Explorer: European tech funding rounds and exits (CC BY 4.0).

About 53k funding rounds since 2012 for ~39k European companies (UK, EU,
Nordics, Switzerland, Israel, Türkiye, ...), each with date, stage, amount
(native currency and EUR at the ECB rate of the day), the named investors, the
news source and a confidence tier; plus ~9k exits (acquisitions, IPOs) with
date, acquirer and value. Read through the keyless public API
(https://funding.tech.eu/api/v1, robots.txt allows /api/v1).

Fetching: rounds and exits are keyset-paginated, 100 rows a page, about 620
requests in all. The API allows 120 requests/min, 600/hour and 2,000/day per
IP and often takes 10-40 s to answer a page, so ``fetch`` splits the walk into
date windows (half-years for rounds, years for exits), runs up to five windows
at once, and starts at most one request every 6.3 s overall (about an hour for
a full pull). Every page is saved under ``data/raw/techeu/<kind>/<window>/``
and each window resumes from its last saved cursor if interrupted. Rounds
without a date fall outside every window and are missed. The API is live, so
the snapshot is pinned by its fetch date (``_state.json``), not a checksum.

Mapping: companies are keyed by Tech.eu company id (no websites in the API);
investors are firms keyed by normalized name, individuals dropped by
``_dealnames.is_person`` in strict mode (European angels are common here).
USD amounts: USD rounds use their native amount; others convert ``amountEur``
with the ECB EUR/USD rate the dataset itself records on USD rounds of the
nearest date (within 10 days), else none.
Exits of type acquisition/merger become ``acquired``, IPO/listing ``ipo``.

License: CC BY 4.0 — cite "Tech.eu Funding Explorer" and link the source URL.
"""

from __future__ import annotations

import bisect
import datetime as dt
import json
import shutil
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from ..http import request
from ..normalize import name_key
from ..records import RAW_DIR, StagingWriter
from . import _dealnames as dn

SOURCE = "techeu"
_API = "https://funding.tech.eu/api/v1"
_RAW = RAW_DIR / SOURCE
_STATE = _RAW / "_state.json"
_PACE_S = 6.3  # seconds between request starts: < 600/hour


def _state() -> dict:
    return json.loads(_STATE.read_text()) if _STATE.exists() else {}


META = {
    "name": "Tech.eu Funding Explorer (European rounds and exits)",
    "url": "https://funding.tech.eu",
    "license": "CC BY 4.0 — cite \"Tech.eu Funding Explorer\" with the source URL",
    "as_of": _state().get("fetched") or dt.date.today().isoformat(),
}


_LOCK = threading.Lock()
_NEXT_SLOT = [0.0]


def _throttle() -> None:
    """Space request starts at least _PACE_S apart across all threads."""
    with _LOCK:
        now = time.monotonic()
        wait = max(0.0, _NEXT_SLOT[0] - now)
        _NEXT_SLOT[0] = max(now, _NEXT_SLOT[0]) + _PACE_S
    time.sleep(wait)


def _windows(kind: str) -> list[tuple[str, str, str]]:
    """(name, from, to) date windows covering 1990 to today."""
    this_year = dt.date.today().year
    if kind == "exits":
        return [("pre2010", "1900-01-01", "2009-12-31")] + [
            (str(y), f"{y}-01-01", f"{y}-12-31") for y in range(2010, this_year + 1)]
    out = [("pre2010", "1900-01-01", "2009-12-31")]
    for y in range(2010, this_year + 1):
        out += [(f"{y}h1", f"{y}-01-01", f"{y}-06-30"), (f"{y}h2", f"{y}-07-01", f"{y}-12-31")]
    return out


def _walk(kind: str, name: str, frm: str, to: str, st: dict) -> None:
    """Page through one date window of /rounds or /exits, resumably."""
    key = f"{kind}/{name}"
    s = st.get(key, {})
    if s.get("done"):
        return
    d = _RAW / kind / name
    d.mkdir(parents=True, exist_ok=True)
    page, cursor = s.get("pages", 0), s.get("next")
    while True:
        q = {"limit": 100, "from": frm, "to": to}
        if cursor:
            q["after"] = cursor
        _throttle()
        data = json.loads(request(f"{_API}/{kind}?{urllib.parse.urlencode(q)}", timeout=180))
        rows = data.get("data")
        if not isinstance(rows, list):
            raise RuntimeError(f"unexpected {kind} payload: {list(data)[:5]}")
        page += 1
        (d / f"{page:05d}.json").write_text(json.dumps(rows, ensure_ascii=False))
        cursor = data.get("nextCursor")
        with _LOCK:
            st[key] = {"pages": page, "next": cursor, "done": not cursor or not rows}
            _STATE.write_text(json.dumps(st, indent=2))
        if st[key]["done"]:
            return


def fetch(refresh: bool = False) -> None:
    _RAW.mkdir(parents=True, exist_ok=True)
    st = _state()
    if refresh or st.get("layout") != 2:
        for kind in ("rounds", "exits"):
            if (_RAW / kind).exists():
                shutil.rmtree(_RAW / kind)
        st = {"layout": 2, "started": dt.date.today().isoformat()}
        _STATE.write_text(json.dumps(st, indent=2))
    if st.get("fetched"):
        return
    jobs = [(k, *w) for k in ("rounds", "exits") for w in _windows(k)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for f in [pool.submit(_walk, *job, st) for job in jobs]:
            f.result()
    st["fetched"] = dt.date.today().isoformat()
    _STATE.write_text(json.dumps(st, indent=2))


def _pages(kind: str):
    """Rows of every saved page, de-duplicated by id."""
    seen: set[str] = set()
    for p in sorted((_RAW / kind).glob("*/*.json")):
        for row in json.loads(p.read_text()):
            if row.get("id") not in seen:
                seen.add(row.get("id"))
                yield row


def _stage(stage: str | None, raw: str | None) -> tuple[str, str | None]:
    s = f"{stage or ''} {raw or ''}".lower()
    for letter in "abcdefghij":
        if f"series {letter}" in s and "pre-series" not in s and "pre series" not in s:
            return "venture", letter.upper()
    for needle, rt in (("pre-seed", "pre_seed"), ("pre seed", "pre_seed"),
                       ("pre-series", "seed"), ("seed", "seed"), ("angel", "angel"),
                       ("grant", "grant"), ("venture debt", "debt"), ("debt", "debt"),
                       ("loan", "debt"), ("convertible", "convertible_note"),
                       ("crowdfund", "equity_crowdfunding"), ("growth", "private_equity"),
                       ("private equity", "private_equity"), ("buyout", "private_equity"),
                       ("secondary", "secondary"), ("post-ipo", "post_ipo_equity"),
                       ("bridge", "venture"), ("early", "venture"), ("late", "venture"),
                       ("venture", "venture"), ("undisclosed", "undisclosed")):
        if needle in s:
            return rt, None
    return "unknown", None


def _founded(v) -> int | None:
    try:
        y = int(v)
    except (TypeError, ValueError):
        return None
    return y if 1800 <= y <= 2026 else None


def _date(v) -> str | None:
    v = (v or "")[:10]
    try:
        dt.date.fromisoformat(v)
    except ValueError:
        return None
    return v


def parse() -> dict[str, int]:
    rounds = list(_pages("rounds"))
    # EUR->USD rates by date, as recorded by the dataset on USD-denominated rounds.
    rates = sorted({(r["date"], r["fx"]["rate"]) for r in rounds
                    if (r.get("currency") or "").upper() == "USD" and (r.get("fx") or {}).get("rate")
                    and _date(r.get("date"))})
    rate_days = [dt.date.fromisoformat(d).toordinal() for d, _ in rates]

    def usd(r: dict) -> int | None:
        if (r.get("currency") or "").upper() == "USD" and r.get("amountNative"):
            return int(r["amountNative"])
        eur, d = r.get("amountEur"), _date(r.get("date"))
        if not eur or not d or not rates:
            return None
        o = dt.date.fromisoformat(d).toordinal()
        i = bisect.bisect_left(rate_days, o)
        best = min((j for j in (i - 1, i) if 0 <= j < len(rates)),
                   key=lambda j: abs(rate_days[j] - o))
        return int(eur * rates[best][1]) if abs(rate_days[best] - o) <= 10 else None

    companies: dict[str, dict] = {}
    firms: dict[str, str] = {}

    def company(c: dict) -> str | None:
        cid = c.get("id")
        if not cid or not (c.get("name") or "").strip():
            return None
        rec = companies.setdefault(cid, {"kind": "company", "key": cid,
                                         "name": c["name"].strip()})
        for k, v in (("country", dn.country_iso3(c.get("country"))),
                     ("city", c.get("city") or None),
                     ("founded", _founded(c.get("founded"))),
                     ("category", ", ".join(c.get("sectors") or []) or None)):
            if v is not None and rec.get(k) is None:
                rec[k] = v
        return cid

    with StagingWriter(SOURCE) as w:
        for r in rounds:
            ck = company(r.get("company") or {})
            if not ck:
                continue
            rtype, code = _stage(r.get("stage"), r.get("rawRoundType"))
            amount = usd(r)
            for inv in dict.fromkeys(dn.split(", ".join(r.get("investors") or []))):
                if dn.is_person(inv, strict=True):
                    continue
                fk = name_key(inv)
                if not fk:
                    continue
                firms.setdefault(fk, inv)
                w.write({
                    "kind": "investment", "firm_key": fk, "company_key": ck,
                    "date": _date(r.get("date")), "round_type": rtype, "round_code": code,
                    "round_amount_usd": amount, "round_key": r.get("id"),
                })

        outcomes = []
        for e in _pages("exits"):
            ck = company(e.get("company") or {})
            t = (e.get("type") or "").lower()
            status = ("ipo" if "ipo" in t or "listing" in t or "spac" in t
                      else "acquired" if t in ("acquisition", "merger", "acquihire",
                                               "acqui-hire", "buyout", "takeover")
                      else None)
            if not ck or not status:
                continue
            buyer = (e.get("acquirors") or "").strip()
            outcomes.append({
                "kind": "outcome", "company_key": ck, "status": status,
                "as_of": META["as_of"], "date": _date(e.get("date")), "basis": "reported",
                "detail": f"{t}" + (f" by {buyer}" if buyer and status == "acquired" else "")
                          + (f" for EUR {int(e['valueEur']):,}" if e.get("valueEur") else ""),
                "url": (e.get("company") or {}).get("pageUrl"),
            })

        for fk, name in firms.items():
            w.write({"kind": "firm", "key": fk, "name": name})
        for rec in companies.values():
            w.write(rec)
        for rec in outcomes:
            w.write(rec)
        return w.counts
