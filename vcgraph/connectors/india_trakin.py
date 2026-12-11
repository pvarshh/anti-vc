"""Indian startup funding deals, Jan 2015 - Jan 2020 (trak.in, via Kaggle).

About 3,000 funding announcements for India-based startups, each with date,
startup, industry, city, the investors named in the announcement, investment
type and amount in USD. Compiled from trak.in's public funding tracker by
Sudalai Rajkumar and published on Kaggle as "Indian Startup Funding"
(kaggle.com/datasets/sudalairajkumar/indian-startup-funding, CC0). Kaggle needs a
login, so we read an identical public copy on GitHub (same file, latest Kaggle
version, 3,044 lines), pinned to a commit and checked by sha256.

Mapping notes:

* Investors are free text. Each name is a firm unless it looks like a person
  (``_dealnames.is_person`` in strict mode: angels dominate this list), or is a
  placeholder such as "Undisclosed investors". Firm keys are normalized names.
* trak.in labels most venture rounds "Private Equity"; those become
  ``venture`` with no series letter. "Seed / Angel" variants become ``seed``.
* Amounts in the file use Indian digit grouping ("20,00,00,000" = 200,000,000).
* No company websites and no outcomes in this source.
"""

from __future__ import annotations

import csv
import re

from ..http import download
from ..normalize import name_key
from ..records import RAW_DIR, StagingWriter
from . import _dealnames as dn

SOURCE = "india_trakin"
META = {
    "name": "Indian Startup Funding 2015-2020 (trak.in, Kaggle: sudalairajkumar)",
    "url": "https://www.kaggle.com/datasets/sudalairajkumar/indian-startup-funding",
    "license": "CC0 1.0 (Kaggle dataset); underlying data from trak.in",
    "as_of": "2020-01-31",
}

_MIRROR = "darpana-chauhan/Indian-Startup-Funding-Analysis"
_COMMIT = "bdad2620817188efdcefdbfdd5f426dd3aad7bee"
_SHA256 = "03823824b982e814c10df9ccb8b7d811726b91d5fecf8eb846d4889e5f354890"
_RAW = RAW_DIR / SOURCE
_FILE = _RAW / "startup_funding.csv"

_FOREIGN = re.compile(r"\b(us|usa|sfo|san |new york|singapore|menlo|palo alto|santa |"
                      r"burnsville|nairobi|bangkok|london|tulangan|california|boston)",
                      re.I)


def fetch(refresh: bool = False) -> None:
    url = f"https://raw.githubusercontent.com/{_MIRROR}/{_COMMIT}/startup_funding.csv"
    download(url, _FILE, sha256=_SHA256, refresh=refresh)


def _date(v: str) -> str | None:
    v = dn.fix_escapes(v or "")
    m = re.fullmatch(r"\s*(\d{1,2})\D+(\d{1,2})\D*(\d{3,4})\s*", v)
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    if y < 100 or 100 <= y < 1000:
        y = 2000 + y % 100
    if not (2010 <= y <= 2020 and 1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _amount(v: str) -> int | None:
    v = re.sub(r"[^\d.]", "", dn.fix_escapes(v or ""))
    try:
        x = float(v) if v else 0
    except ValueError:
        return None
    return int(x) if x > 0 else None


def _round(v: str) -> tuple[str, str | None]:
    t = re.sub(r"\s+", " ", dn.fix_escapes(v or "")).strip().lower()
    m = re.search(r"series ([a-j])\b", t)
    if m and "pre" not in t:
        return "venture", m.group(1).upper()
    if "pre-series" in t or "pre series" in t:
        return "seed", None
    if "debt" in t:
        return "debt", None
    if "seed" in t or "angle" in t:
        return "seed", None
    if "angel" in t:
        return "angel", None
    if t.startswith("private equity") or t in ("venture", "venture round", "single venture",
                                               "bridge round", "corporate round",
                                               "venture - series unknown"):
        return "venture", None
    return "unknown", None


def _clean(v: str | None) -> str | None:
    v = re.sub(r"\s+", " ", dn.fix_escapes(v or "")).strip()
    return v if v and v.lower() not in ("nan", "n/a", "na", "") else None


def parse() -> dict[str, int]:
    with open(_FILE, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    with StagingWriter(SOURCE) as w:
        companies: set[str] = set()
        firms: dict[str, str] = {}
        seen: set[tuple] = set()
        for r in rows:
            name = _clean(r["Startup Name"])
            ck = name_key(name or "")
            if not ck:
                continue
            if ck not in companies:
                companies.add(ck)
                city = _clean(r["City  Location"])
                w.write({
                    "kind": "company", "key": ck, "name": name,
                    "country": None if city and _FOREIGN.search(city) else "IND",
                    "city": city, "category": _clean(r["Industry Vertical"]),
                })
            date = _date(r["Date dd/mm/yyyy"])
            rtype, code = _round(r["InvestmentnType"])
            for inv in dn.split(r["Investors Name"]):
                if dn.is_person(inv, strict=True):
                    continue
                fk = name_key(inv)
                if not fk:
                    continue
                firms.setdefault(fk, inv)
                k = (fk, ck, date, rtype)
                if k in seen:
                    continue
                seen.add(k)
                w.write({
                    "kind": "investment", "firm_key": fk, "company_key": ck,
                    "date": date, "round_type": rtype, "round_code": code,
                    "round_amount_usd": _amount(r["Amount in USD"]),
                    "round_key": f"sr:{r['Sr No'].strip()}",
                })
        for fk, name in firms.items():
            w.write({"kind": "firm", "key": fk, "name": name})
        return w.counts
