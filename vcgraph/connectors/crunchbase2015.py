"""Crunchbase Data Export, 4 December 2015 (CSV mirror by Peter Tripp).

168k investments by 30k investors in 66k companies across ~100 countries, with
each company's status (operating / acquired / ipo / closed) as of the export.
Investments by individual people are left out: the graph tracks institutions.

License: CC BY-NC 4.0 (non-commercial, attribution to Crunchbase).
"""

from __future__ import annotations

import csv
from collections import defaultdict

from ..http import download
from ..normalize import domain, iso3
from ..records import RAW_DIR, StagingWriter

SOURCE = "crunchbase2015"
META = {
    "name": "Crunchbase Data Export (Dec 2015)",
    "url": "https://github.com/notpeter/crunchbase-data",
    "license": "CC BY-NC 4.0 — data from Crunchbase",
    "as_of": "2015-12-04",
}

_COMMIT = "be8711fd4ee6b81110d243eb887ccc6bc8513601"
_FILES = {
    "investments.csv": "9980cc2c62e22021b2c32b04ee71e5b76db8f27f47f0f7bd7f519f07789b3ca7",
    "companies.csv": "3d3a8f386f1cd64e65b6f7a4cb57b464d5ed448202c0df45d9f80645d70e2354",
    "acquisitions.csv": "5bef083fa9b47089ee084a5a1a24f7cda0d7bf6b873bfa7cd31db5d8f4f50330",
}
_RAW = RAW_DIR / SOURCE

_ROUND_TYPES = {
    "venture": "venture", "seed": "seed", "angel": "angel",
    "undisclosed": "undisclosed", "private_equity": "private_equity",
    "debt_financing": "debt", "convertible_note": "convertible_note",
    "grant": "grant", "equity_crowdfunding": "equity_crowdfunding",
    "product_crowdfunding": "product_crowdfunding",
    "post_ipo_equity": "post_ipo_equity", "post_ipo_debt": "post_ipo_debt",
    "non_equity_assistance": "non_equity_assistance",
    "secondary_market": "secondary",
}


def fetch(refresh: bool = False) -> None:
    for name, sha in _FILES.items():
        url = f"https://raw.githubusercontent.com/notpeter/crunchbase-data/{_COMMIT}/{name}"
        download(url, _RAW / name, sha256=sha, refresh=refresh)


def _rows(name: str):
    with open(_RAW / name, encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def _int(v: str) -> int | None:
    v = (v or "").strip()
    return int(float(v)) if v and v.replace(".", "", 1).isdigit() else None


def _year(v: str) -> int | None:
    y = _int((v or "")[:4])
    return y if y and 1800 <= y <= 2015 else None


def _date(v: str) -> str | None:
    v = (v or "").strip()
    return v if len(v) >= 4 and v[:4].isdigit() and 1800 <= int(v[:4]) <= 2015 else None


def parse() -> dict[str, int]:
    acquired_at: dict[str, str] = {}
    for r in _rows("acquisitions.csv"):
        d = _date(r["acquired_at"])
        p = r["company_permalink"]
        if d and (p not in acquired_at or d < acquired_at[p]):
            acquired_at[p] = d

    with StagingWriter(SOURCE) as w:
        seen_companies: set[str] = set()
        for r in _rows("companies.csv"):
            p = r["permalink"]
            seen_companies.add(p)
            dom = domain(r["homepage_url"])
            ids = {"crunchbase": p}
            if dom:
                ids["domain"] = dom
            w.write({
                "kind": "company", "key": p, "name": r["name"] or p.rsplit("/", 1)[-1],
                "domain": dom, "country": iso3(r["country_code"]),
                "city": r["city"] or None, "category": r["category_list"] or None,
                "founded": _year(r["founded_at"]),
                "funding_total_usd": _int(r["funding_total_usd"]), "ids": ids,
            })
            status = r["status"]
            if status in ("operating", "closed", "acquired", "ipo"):
                w.write({
                    "kind": "outcome", "company_key": p, "status": status,
                    "as_of": META["as_of"], "basis": "reported",
                    "date": acquired_at.get(p) if status == "acquired" else None,
                })

        firms: dict[str, dict] = {}
        for r in _rows("investments.csv"):
            fp = r["investor_permalink"]
            if not fp.startswith("/organization/"):
                continue  # people and blank investors
            cp = r["company_permalink"]
            if cp not in seen_companies:
                seen_companies.add(cp)
                w.write({"kind": "company", "key": cp, "name": r["company_name"] or cp,
                         "country": iso3(r["company_country_code"]),
                         "city": r["company_city"] or None, "ids": {"crunchbase": cp}})
            if fp not in firms:
                firms[fp] = {"kind": "firm", "key": fp, "name": r["investor_name"] or fp,
                             "country": iso3(r["investor_country_code"]),
                             "city": r["investor_city"] or None,
                             "ids": {"crunchbase": fp}}
            w.write({
                "kind": "investment", "firm_key": fp, "company_key": cp,
                "date": _date(r["funded_at"]),
                "round_type": _ROUND_TYPES.get(r["funding_round_type"], "unknown"),
                "round_code": r["funding_round_code"] or None,
                "round_amount_usd": _int(r["raised_amount_usd"]),
                "round_key": r["funding_round_permalink"] or None,
            })
        for f in firms.values():
            w.write(f)
        return w.counts
