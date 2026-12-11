"""CB Insights "Global Unicorn Club": private companies valued at $1B+, with
up to four "select investors" each. Two snapshots:

* March 2022 — 1,074 companies, as republished by Maven Analytics' Data
  Playground (labelled "Public Domain"; source CB Insights). Adds founding
  year and total funding. Read from a public GitHub copy (Kaggle-free).
* mid-2025 — 1,277 companies, the list as downloaded from cbinsights.com
  (latest "date joined" 25 Jun 2025), from a public GitHub copy.

Both copies are pinned to a commit and checked by sha256.

Each listed investor becomes a firm (people such as "Elon Musk" are dropped by
``_dealnames.is_person``) with an undated investment in the company; the list
does not say which round. Being on the list means the company was private and
operating at the snapshot date, so each snapshot gives an ``operating`` outcome
with that ``as_of``. Companies that left the list between snapshots are not
inferred to have exited or failed.

Terms: CB Insights publishes the list free on its site (cbinsights.com/research-
unicorn-companies) under its terms of use; Maven Analytics labels its copy
Public Domain. Use for research / non-commercial purposes, citing CB Insights.
"""

from __future__ import annotations

import csv
import re

from ..http import download
from ..normalize import name_key
from ..records import RAW_DIR, StagingWriter
from . import _dealnames as dn

SOURCE = "cbinsights_unicorns"
META = {
    "name": "CB Insights Global Unicorn Club (Mar 2022 and mid-2025 snapshots)",
    "url": "https://www.cbinsights.com/research-unicorn-companies",
    "license": "CB Insights public list (CB Insights terms; research use, cite CB Insights); "
               "2022 copy labelled Public Domain by Maven Analytics",
    "as_of": "2025-06-30",
}

_SNAPSHOTS = [
    # (file, url, sha256, as_of)
    ("unicorns_2022-03.csv",
     "https://raw.githubusercontent.com/kauvinlucas/maven-unicorn-challenge/"
     "5222eeac9af2066c571b1a45f23de5849580f6f6/data/Unicorn_Companies.csv",
     "276c50e2a4d86fdeb73fc6edab53a8740085d28a07a2014fe2deb42be74e7106", "2022-03-31"),
    ("unicorns_2025-06.csv",
     "https://raw.githubusercontent.com/DebojyotiMishra/AskPostgreSQL/"
     "9d2962134b2d61ac33307b29c84ca084eefee341/unicorns.csv",
     "12b0f52a23c60d6df025e7dd3508375f6bfe2c080fe566e660a2974a7305cc3b", "2025-06-30"),
]
_RAW = RAW_DIR / SOURCE


def fetch(refresh: bool = False) -> None:
    for name, url, sha, _ in _SNAPSHOTS:
        download(url, _RAW / name, sha256=sha, refresh=refresh)


def _money(v: str | None) -> int | None:
    """'$8B' -> 8_000_000_000, '$200M' -> 200_000_000, '350.00' (billions) -> 350e9."""
    m = re.fullmatch(r"\$?\s*([\d.]+)\s*([BMK]?)", (v or "").strip(), re.I)
    if not m:
        return None
    scale = {"B": 1e9, "M": 1e6, "K": 1e3, "": 1e9}[m.group(2).upper()]
    return int(float(m.group(1)) * scale)


def _date(v: str | None) -> str | None:
    v = (v or "").strip()
    if re.fullmatch(r"\d{4}-\d\d-\d\d", v):
        return v
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else None


def _year(v: str | None) -> int | None:
    v = (v or "").strip()
    return int(v) if v.isdigit() and 1800 <= int(v) <= 2026 else None


def parse() -> dict[str, int]:
    companies: dict[str, dict] = {}
    firms: dict[str, str] = {}
    links: set[tuple[str, str]] = set()
    outcomes: list[dict] = []
    for name, _, _, as_of in _SNAPSHOTS:
        with open(_RAW / name, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                cname = (r.get("Company") or "").strip()
                country = dn.country_iso3(r.get("Country"))
                ck = name_key(cname)
                if not ck:
                    continue
                ck = f"{ck}:{country or 'XXX'}"
                rec = companies.setdefault(ck, {"kind": "company", "key": ck, "name": cname,
                                                "country": country})
                for field, value in (("city", (r.get("City") or "").strip() or None),
                                     ("category", (r.get("Industry") or "").strip() or None),
                                     ("founded", _year(r.get("Year Founded"))),
                                     ("funding_total_usd", _money(r.get("Funding")))):
                    if value is not None and rec.get(field) is None:
                        rec[field] = value
                valuation = _money(r.get("Valuation") or r.get("Valuation (B)"))
                joined = _date(r.get("Date Joined"))
                outcomes.append({
                    "kind": "outcome", "company_key": ck, "status": "operating",
                    "as_of": as_of, "basis": "reported", "url": META["url"],
                    "detail": "private unicorn on CB Insights list"
                              + (f", valued ${valuation / 1e9:g}B" if valuation else "")
                              + (f", joined {joined}" if joined else ""),
                })
                for inv in dn.split(r.get("Select Investors")):
                    if dn.is_person(inv):
                        continue
                    fk = name_key(inv)
                    if fk:
                        firms.setdefault(fk, inv)
                        links.add((fk, ck))
    with StagingWriter(SOURCE) as w:
        for fk, fname in firms.items():
            w.write({"kind": "firm", "key": fk, "name": fname})
        for rec in companies.values():
            w.write(rec)
        for fk, ck in sorted(links):
            w.write({"kind": "investment", "firm_key": fk, "company_key": ck})
        for rec in outcomes:
            w.write(rec)
        return w.counts
