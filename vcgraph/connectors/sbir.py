"""U.S. SBIR/STTR awards (sbir.gov bulk award data, abstracts omitted).

Every Small Business Innovation Research / Technology Transfer award since 1983
(about 200k awards to some 40k companies): awarding agency and branch, phase,
date, amount, the company's UEI/DUNS, size, address and — for most companies —
its website. Federal agencies are the investors (``type_hint: government``,
round type ``grant``; the phase goes in ``round_code``). The company websites
make this a large source of U.S. tech-company domains for matching, and SBIR
recipients are a common pool for later venture rounds.

Download: the "no abstract" CSV, pinned to the Internet Archive capture of
9 Nov 2026 (the live file at data.www.sbir.gov is regenerated monthly) and
checked by sha256. Contact and principal-investigator columns (names, emails,
phones of individuals) are never read into records.

License: U.S. federal government data (SBA / sbir.gov), public domain in the U.S.
"""

from __future__ import annotations

import csv
import re

from ..http import download
from ..normalize import domain, name_key
from ..records import RAW_DIR, StagingWriter

SOURCE = "sbir"
META = {
    "name": "SBIR/STTR awards (sbir.gov award data, no abstracts)",
    "url": "https://www.sbir.gov/data-resources",
    "license": "U.S. government work (SBA / sbir.gov), public domain",
    "as_of": "2026-11-09",
}

_ORIGIN = ("https://data.www.sbir.gov/mod_awarddatapublic_no_abstract/"
           "award_data_no_abstract.csv")
_URL = f"https://web.archive.org/web/20261109184935id_/{_ORIGIN}"
_SHA256 = "c141711fb93353e422bb01cd1fb461a126632e84bdf85b33e1f9fe6b3f3a1086"
_RAW = RAW_DIR / SOURCE
_FILE = _RAW / "award_data_no_abstract-2026-11-09.csv"

_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
    "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI",
    "wyoming": "WY", "puerto rico": "PR",
}


def fetch(refresh: bool = False) -> None:
    download(_URL, _FILE, sha256=_SHA256, refresh=refresh)


def _date(v: str | None) -> str | None:
    v = (v or "").strip()[:10]
    return v if re.fullmatch(r"(19[89]\d|20[0-2]\d)-\d\d-\d\d", v) else None


def _amount(v: str | None) -> int | None:
    try:
        x = float((v or "").replace(",", "").replace("$", ""))
    except ValueError:
        return None
    return int(x) if x > 0 else None


def _id(v: str | None) -> str | None:
    v = (v or "").strip().upper()
    return v if v and v not in ("N/A", "NA", "NONE", "0", "000000000") and len(v) >= 9 else None


def _site(v: str | None) -> str | None:
    v = (v or "").strip()
    if not v or "@" in v or v.lower() in ("n/a", "na", "none"):
        return None
    return domain(v)


def parse() -> dict[str, int]:
    with open(_FILE, encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("Company") or "").strip()]

    def state_of(r: dict) -> str:
        st = (r.get("State") or "").strip()
        return _STATES.get(st.lower(), st.upper()[:2])

    # Old awards lack UEI/DUNS: key them by the UEI (else DUNS) the same
    # company name + state carries on newer awards, when that is unambiguous.
    by_name: dict[tuple[str, str], set[str]] = {}
    for r in rows:
        uei, duns = _id(r.get("UEI")), _id(r.get("Duns"))
        if uei or duns:
            nk = (name_key(r["Company"]), state_of(r))
            by_name.setdefault(nk, set()).add(f"uei:{uei}" if uei else f"duns:{duns}")

    companies: dict[str, dict] = {}
    firms: dict[str, dict] = {}
    with StagingWriter(SOURCE) as w:
        for r in rows:
            name = r["Company"].strip()
            uei, duns = _id(r.get("UEI")), _id(r.get("Duns"))
            state = state_of(r)
            nk = (name_key(name), state)
            known = by_name.get(nk, set())
            ck = (f"uei:{uei}" if uei else f"duns:{duns}" if duns
                  else next(iter(known)) if len(known) == 1
                  else f"n:{nk[0]}:{state}")
            dom = _site(r.get("Company Website"))
            rec = companies.get(ck)
            if rec is None:
                rec = companies[ck] = {"kind": "company", "key": ck, "name": name,
                                       "country": "USA",
                                       "city": (r.get("City") or "").strip().title() or None}
            if dom and not rec.get("domain"):
                rec["domain"] = dom
                rec["ids"] = {"domain": dom}

            agency = (r.get("Agency") or "").strip()
            branch = (r.get("Branch") or "").strip()
            if not agency:
                continue
            fname = branch if branch and branch.lower() != agency.lower() else agency
            fk = "sbir:" + name_key(f"{agency} {branch}")
            if fk not in firms:
                firms[fk] = {"kind": "firm", "key": fk,
                             "name": fname + (f" ({agency})" if fname != agency else ""),
                             "country": "USA", "type_hint": "government"}
            program = (r.get("Program") or "").strip().upper()
            phase = (r.get("Phase") or "").strip()
            date = _date(r.get("Proposal Award Date"))
            if not date:
                y = (r.get("Award Year") or "").strip()
                date = y if re.fullmatch(r"(19[89]\d|20[0-2]\d)", y) else None
            w.write({
                "kind": "investment", "firm_key": fk, "company_key": ck,
                "date": date, "round_type": "grant",
                "round_code": " ".join(x for x in (program, phase) if x) or None,
                "round_amount_usd": _amount(r.get("Award Amount")),
                "round_key": (r.get("Agency Tracking Number") or r.get("Contract")
                              or "").strip() or None,
            })
        for rec in firms.values():
            w.write(rec)
        for rec in companies.values():
            w.write(rec)
        return w.counts
