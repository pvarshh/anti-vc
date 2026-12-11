"""CrunchBase 2013 Snapshot (MySQL dump of 12 Dec 2013, mirrored on GitHub).

The snapshot CrunchBase released for research before its 2014 relaunch: every
company, financial organization and person profile, with funding rounds and
their investors, venture funds raised, acquisitions and IPOs. Compared with the
Dec 2015 export (``crunchbase2015``) it adds:

* investor websites (the 2015 export has none), founding years and locations;
* 1,500 venture funds with size and date (``fund`` records);
* exit dates: ``closed_at`` for shut-down companies, IPO dates and tickers,
  acquisition dates with acquirer and price;
* a second, earlier status reading (as of 2013-12-12) for each company, and
  profiles deleted or merged before 2015.

Investments by people are left out: the graph tracks institutions. Companies
investing from their balance sheet become firms with type ``corporate_vc``.
Company records cover every company with a funding round or with a reported
exit (closed / acquired / ipo).

Crunchbase ids: 2013 permalinks ("/company/foo", "/financial-organization/foo")
became "/organization/foo" in 2014, so ``ids.crunchbase`` uses that form to line
up with ``crunchbase2015``. Slugs used by both a company and a financial
organization in 2013 are ambiguous after the merge and get no crunchbase id.

Mirror: github.com/akestner/crunchbase-db (Git LFS, pinned to a commit; the LFS
object ids are the files' sha256). The dump is parsed as data; nothing in it is
executed.

License: the snapshot's own license.txt — "By using this data, you agree to
follow the CrunchBase Terms of Service ... 'Access to CrunchBase 2013
Snapshot'" (research use; do not redistribute the files).
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterator

from ..http import download
from ..normalize import domain, iso3
from ..records import RAW_DIR, StagingWriter

SOURCE = "crunchbase2013"
META = {
    "name": "CrunchBase 2013 Snapshot",
    "url": "https://github.com/akestner/crunchbase-db",
    "license": "CrunchBase 2013 Snapshot terms (CrunchBase ToS, research use; "
               "no redistribution of the files)",
    "as_of": "2013-12-12",
}

_REPO = "akestner/crunchbase-db"
_COMMIT = "bc1a42c50bf0204672acaedfc67353479fdd8c8d"
_FILES = {
    "cb_objects.sql": "ceb45324f16a8657246acf4a17d44412c79b43fed8f4aa7b7704b450860e0afa",
    "cb_funding_rounds.sql": "af326f9bafacc679aaa3e9b25033fae7672c2b930ce180cb666b222c90eaf710",
    "cb_investments.sql": "80c746c97b64e8bef71e6617d6493fa62160b78a07d183ad5a77d2e22f441bb2",
    "cb_funds.sql": "a4fdef97366c50035f4cd409ea519710385e7998bd11b0d7f795c4533b4f52de",
    "cb_ipos.sql": "8e8a10bcdc9c9793a7b45cf56555f65f7ad6c87cbe4375c1824e695322783e86",
    "cb_acquisitions.sql": "71a711d7bf7f584694f509987b249cfd464b8321dd568ea5c6212471d8c37fe8",
}
_RAW = RAW_DIR / SOURCE

# 2013 round types/codes -> contract round_type, series letter.
_SERIES = {"a": "A", "b": "B", "c": "C", "d": "D", "e": "E", "f": "F", "g": "G"}
_CODE_TYPES = {
    "angel": "angel", "seed": "seed", "debt_round": "debt", "grant": "grant",
    "private_equity": "private_equity", "crowd": "product_crowdfunding",
    "crowd_equity": "equity_crowdfunding", "convertible": "convertible_note",
    "secondary_market": "secondary", "post_ipo_equity": "post_ipo_equity",
    "post_ipo_debt": "post_ipo_debt", "partial": "venture",
    "unattributed": "venture",
}
_TYPE_TYPES = {
    "angel": "angel", "series-a": "venture", "series-b": "venture",
    "series-c+": "venture", "venture": "venture", "private-equity": "private_equity",
    "crowdfunding": "equity_crowdfunding", "post-ipo": "post_ipo_equity",
    "other": "unknown",
}
_US_EXCHANGES = {"NASDAQ", "NYSE", "AMEX", "NYSEMKT", "NYSEAMEX", "NYSEARCA"}


def fetch(refresh: bool = False) -> None:
    for name, sha in _FILES.items():
        url = f"https://media.githubusercontent.com/media/{_REPO}/{_COMMIT}/data/{name}"
        download(url, _RAW / name, sha256=sha, refresh=refresh)


# --- MySQL dump reader -----------------------------------------------------

_TOKEN = re.compile(rb"'((?:[^'\\]|\\.)*)'|(NULL)|(-?[0-9][0-9.eE+-]*)|([(),])", re.S)
_ESC = re.compile(rb"\\(.)", re.S)
_ESC_MAP = {b"0": b"\x00", b"n": b"\n", b"r": b"\r", b"t": b"\t", b"Z": b"\x1a",
            b"b": b"\b"}


def _text(raw: bytes) -> str:
    if b"\\" in raw:
        raw = _ESC.sub(lambda m: _ESC_MAP.get(m.group(1), m.group(1)), raw)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _table(name: str) -> Iterator[dict]:
    """Rows of one table from a mysqldump file, as {column: str | None}."""
    cols: list[str] = []
    with open(_RAW / name, "rb") as f:
        in_create = False
        for line in f:
            if line.startswith(b"CREATE TABLE"):
                in_create = True
                continue
            if in_create:
                m = re.match(rb'\s+"(\w+)"\s', line)
                if m:
                    cols.append(m.group(1).decode())
                    continue
                if not line.startswith(b"  "):
                    in_create = False
            if not line.startswith(b"INSERT INTO"):
                continue
            start = line.index(b" VALUES ") + 8
            row: list = []
            depth = 0
            for m in _TOKEN.finditer(line, start):
                s, null, num, punct = m.groups()
                if punct == b"(":
                    depth += 1
                    row = []
                elif punct == b")":
                    depth -= 1
                    yield dict(zip(cols, row))
                elif punct == b",":
                    continue
                elif depth:
                    if s is not None:
                        row.append(_text(s))
                    elif null:
                        row.append(None)
                    else:
                        row.append(num.decode())


# --- field helpers ----------------------------------------------------------

def _date(v: str | None) -> str | None:
    if not v or v.startswith("0000"):
        return None
    y = int(v[:4])
    return v[:10] if 1800 <= y <= 2013 else None


def _year(v: str | None) -> int | None:
    d = _date(v)
    return int(d[:4]) if d else None


def _num(v: str | None) -> float | None:
    try:
        x = float(v) if v not in (None, "") else None
    except ValueError:
        return None
    return int(x) if x is not None and x > 0 else None


def _slug(permalink: str | None) -> str | None:
    return permalink.rsplit("/", 1)[-1] if permalink else None


def _ticker(symbol: str | None) -> str | None:
    """'NASDAQ:AAPL' -> 'AAPL'; non-US listings -> None (tickers repeat across
    exchanges)."""
    if not symbol or ":" not in symbol:
        return None
    exch, tick = symbol.split(":", 1)
    exch = exch.strip().upper().replace(" ", "")
    tick = tick.strip().upper()
    if exch in _US_EXCHANGES and re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", tick):
        return tick
    return None


def _round(r: dict) -> tuple[str, str | None]:
    t = (r.get("funding_round_type") or "").lower()
    c = (r.get("funding_round_code") or "").lower()
    if c in _SERIES:
        return "venture", _SERIES[c]
    if c in _CODE_TYPES:
        return _CODE_TYPES[c], None
    return _TYPE_TYPES.get(t, "unknown"), None


# --- parse ------------------------------------------------------------------

def parse() -> dict[str, int]:
    rounds = {r["funding_round_id"]: r for r in _table("cb_funding_rounds.sql")}
    funded: set[str] = {r["object_id"] for r in rounds.values()}
    investments = [r for r in _table("cb_investments.sql")
                   if (r["investor_object_id"] or "")[:2] in ("f:", "c:")]
    investors = {r["investor_object_id"] for r in investments}
    funded |= {r["funded_object_id"] for r in investments}
    funds = list(_table("cb_funds.sql"))
    investors |= {r["object_id"] for r in funds}

    ipos: dict[str, dict] = {}
    for r in _table("cb_ipos.sql"):
        prev = ipos.get(r["object_id"])
        if prev is None or (_date(r["public_at"]) or "9") < (_date(prev["public_at"]) or "9"):
            ipos[r["object_id"]] = r
    acqs: dict[str, dict] = {}
    for r in _table("cb_acquisitions.sql"):
        prev = acqs.get(r["acquired_object_id"])
        if prev is None or (_date(r["acquired_at"]) or "9") < (_date(prev["acquired_at"]) or "9"):
            acqs[r["acquired_object_id"]] = r

    # One pass over the 340 MB objects table, keeping only what we emit.
    objects: dict[str, dict] = {}
    names: dict[str, str] = {}
    slug_types: dict[str, set[str]] = defaultdict(set)
    acquirers = {r["acquiring_object_id"] for r in acqs.values()}
    keep_cols = ("id", "entity_type", "name", "permalink", "category_code",
                 "status", "founded_at", "closed_at", "homepage_url",
                 "country_code", "city", "funding_total_usd")
    for o in _table("cb_objects.sql"):
        oid, et = o["id"], o["entity_type"]
        if et in ("Company", "FinancialOrg"):
            slug = _slug(o["permalink"])
            if slug:
                slug_types[slug].add(et)
        if oid in acquirers:
            names[oid] = o["name"] or ""
        wanted = oid in investors or (
            et == "Company" and (oid in funded or o["status"] in ("closed", "acquired", "ipo")))
        if wanted and et in ("Company", "FinancialOrg"):
            objects[oid] = {k: o.get(k) for k in keep_cols}

    def ids(o: dict) -> dict:
        out = {}
        slug = _slug(o["permalink"])
        if slug and len(slug_types.get(slug, ())) == 1:
            out["crunchbase"] = f"/organization/{slug}"
        dom = domain(o["homepage_url"])
        if dom:
            out["domain"] = dom
        return out

    with StagingWriter(SOURCE) as w:
        # Firms: financial organizations, plus companies that invested.
        for oid in sorted(investors):
            o = objects.get(oid)
            if o is None:
                continue
            w.write({
                "kind": "firm", "key": oid, "name": o["name"] or _slug(o["permalink"]) or oid,
                "country": iso3(o["country_code"]), "city": o["city"] or None,
                "website": o["homepage_url"] or None,
                "type_hint": "corporate_vc" if o["entity_type"] == "Company" else None,
                "founded": _year(o["founded_at"]), "ids": ids(o) or None,
            })

        # Companies and their reported status.
        company_keys: set[str] = set()
        for oid, o in objects.items():
            if o["entity_type"] != "Company" or not (
                    oid in funded or o["status"] in ("closed", "acquired", "ipo")):
                continue
            company_keys.add(oid)
            i = ids(o)
            ipo = ipos.get(oid)
            tick = _ticker(ipo["stock_symbol"]) if ipo else None
            if tick:
                i["ticker"] = tick
            w.write({
                "kind": "company", "key": oid,
                "name": o["name"] or _slug(o["permalink"]) or oid,
                "domain": i.get("domain"), "country": iso3(o["country_code"]),
                "city": o["city"] or None, "category": o["category_code"] or None,
                "founded": _year(o["founded_at"]),
                "funding_total_usd": _num(o["funding_total_usd"]), "ids": i or None,
            })
            status = o["status"]
            if status not in ("operating", "closed", "acquired", "ipo"):
                continue
            date = detail = url = None
            if status == "closed":
                date = _date(o["closed_at"])
            elif status == "acquired" and oid in acqs:
                a = acqs[oid]
                date, url = _date(a["acquired_at"]), a["source_url"] or None
                buyer = names.get(a["acquiring_object_id"])
                price = _num(a["price_amount"])
                detail = "acquired" + (f" by {buyer}" if buyer else "") + (
                    f" for {price:,} {a['price_currency_code'] or 'USD'}" if price else "")
            elif status == "ipo" and ipo:
                date, url = _date(ipo["public_at"]), ipo["source_url"] or None
                detail = f"IPO {ipo['stock_symbol']}" if ipo["stock_symbol"] else None
            w.write({
                "kind": "outcome", "company_key": oid, "status": status,
                "as_of": META["as_of"], "date": date, "basis": "reported",
                "detail": detail, "url": url,
            })

        for r in investments:
            fk, ck = r["investor_object_id"], r["funded_object_id"]
            rd = rounds.get(r["funding_round_id"])
            if fk not in objects or ck not in company_keys or rd is None:
                continue
            rtype, code = _round(rd)
            w.write({
                "kind": "investment", "firm_key": fk, "company_key": ck,
                "date": _date(rd["funded_at"]), "round_type": rtype, "round_code": code,
                "round_amount_usd": _num(rd["raised_amount_usd"]),
                "round_key": f"r:{rd['funding_round_id']}",
            })

        for r in funds:
            if r["object_id"] not in objects:
                continue
            usd = (r["raised_currency_code"] or "USD").upper() == "USD"
            w.write({
                "kind": "fund", "key": f"fund:{r['fund_id']}", "firm_key": r["object_id"],
                "name": r["name"] or f"Fund {r['fund_id']}",
                "vintage": _year(r["funded_at"]),
                "size_usd": _num(r["raised_amount"]) if usd else None,
            })
        return w.counts
