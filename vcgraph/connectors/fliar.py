"""Fliar BI open data samples (CC BY-NC 4.0): funding rounds 2015-2026, an
investor directory, VC/PE fund raises, M&A deals and IPOs.

Fliar BI extracts deals from business news with its "Radar" pipeline and links
each to a company record with its web domain. It publishes fixed, hash-selected
samples of each dataset on GitHub (github.com/Busineessfree/*), also mirrored
on Kaggle, Hugging Face, Zenodo and Mendeley Data (doi:10.17632/26z825m62x.1).
We read these files, each pinned to a commit and checked by sha256:

* funding rounds — global (2019-2026), U.S., U.K., AI and India (2015-2026)
  samples, about 32k distinct rounds after de-duplication by ``round_id``. Each
  round names its *lead* investor only (``investor_count`` says how many there
  were), so ``investment`` records here are lead investments (``lead: true``).
* investor directory — 8.8k investors with domain, HQ and type (VC, PE, CVC,
  government, accelerator, bank/debt, other).
* fund raises 2010-2026 — 5.6k funds with manager, type, size and year.
* M&A 2019-2026 — completed or announced acquisitions/mergers of 50% or more
  become ``acquired`` outcomes for the target (announced deals are marked so in
  ``detail``; pending and terminated deals are skipped).
* IPO tracker 2019-2026 — completed listings become ``ipo`` outcomes (SPAC
  shells' own IPOs are skipped).

Quality: fields are machine-extracted from news. Spot checks show some lead
investors misattributed between rounds and some non-fund companies listed as
fund managers; treat this source as lower confidence than curated databases.
Companies are keyed by domain (every funding row has one), firms by normalized
name so lead investors line up with the directory. Individuals named as lead
investors are dropped (``_dealnames.is_person``).
"""

from __future__ import annotations

import csv
import re

from ..http import download
from ..normalize import domain as norm_domain, name_key
from ..records import RAW_DIR, StagingWriter
from . import _dealnames as dn

SOURCE = "fliar"
META = {
    "name": "Fliar BI open data samples (funding, investors, funds, M&A, IPOs)",
    "url": "https://github.com/Busineessfree/open-company-datasets",
    "license": "CC BY-NC 4.0 — Fliar BI (data produced with the Radar API)",
    "as_of": "2026-10-17",
}

_FILES = {  # repo: (commit, file, sha256)
    "global-startup-funding": (
        "225b3e0e84e5ed4a45b5311b20760930cfde9c72", "global_startup_funding_sample.csv",
        "1f1602f2a8266418899457527aec906ab32f8e19b97375c06f673492ee7e03f0"),
    "us-startup-funding-2019-2026": (
        "d8e46ef7e5a60e25ac7775baa655253d0e4befda", "us_startup_funding_2019_2026_sample.csv",
        "38c6030f145a4daae5b00b3a6985bab978263c23809231e92858db68d05b1bc5"),
    "uk-startup-funding-2019-2026": (
        "105adcfb6f0721a8e68c6fa768d68d051e7deb4f", "uk_startup_funding_2019_2026_sample.csv",
        "a408c03060b6b12a453f9cf3a315c71026c8ba5f273529cfcdb8ce10d06c8c06"),
    "ai-startup-funding": (
        "c4c8ebb9412524f04e07bd6f5c3747b69c630115", "ai_startup_funding_sample.csv",
        "a433d61aa20a6f7970c71f32798b67a8fa4e08e878e8a7dcbc37308c1545f223"),
    "india-startup-funding": (
        "4c5964a5360377593c7dcf0c2191177a94e94811", "india_startup_funding_sample.csv",
        "35f7ac33d37f71cbb4c827aa3cdc260bd77b335351b6be2562175768a1b785a1"),
    "vc-investor-directory": (
        "50e7ef28741cfdc113062fe681aea88edd214a2b", "vc_investor_directory_sample.csv",
        "480f85a67fdb354644ff2091cf9a09dcb5cfcbad9f3e4085865ede03a27c80e9"),
    "vc-pe-fund-raises": (
        "2e5128a54cd9072d7a76dba4b229b39a13dcab27", "vc_pe_fund_raises_sample.csv",
        "a9855a989e578ac822cccbf5cf7e202c5af87b816771a4bc9abfff1b6a4bef4c"),
    "mergers-acquisitions-2019-2026": (
        "fb8623e190b18eed1018394620c4297cb22a837f", "mergers_acquisitions_2019_2026_sample.csv",
        "c24287d3bea1730b5a4e8bdce0a09e3db012d95cd006066270809c3c7100c2f1"),
    "ipo-tracker-2019-2026": (
        "5665509b64eb323e1e530556db790ad21859da4f", "ipo_tracker_2019_2026_sample.csv",
        "41128e1e9cbbaae72562ea045b3cba589c81dfca8a1d1d20a7f75ce05b585908"),
}
_FUNDING = ("global-startup-funding", "us-startup-funding-2019-2026",
            "uk-startup-funding-2019-2026", "ai-startup-funding", "india-startup-funding")
_RAW = RAW_DIR / SOURCE

_STAGES = {
    "seed": ("seed", None), "pre-seed": ("pre_seed", None), "angel": ("angel", None),
    "pre-series a": ("seed", None), "debt": ("debt", None), "venture debt": ("debt", None),
    "growth / pe": ("private_equity", None), "grant": ("grant", None),
    "bridge": ("venture", None), "strategic": ("venture", None),
    "convertible note": ("convertible_note", None),
    "crowdfunding": ("equity_crowdfunding", None), "undisclosed": ("undisclosed", None),
}
_FIRM_TYPES = {"VC": "vc", "PE": "private_equity", "CVC": "corporate_vc",
               "government": "government", "accelerator": "accelerator",
               "bank-debt": "lender", "other": None}
_US_EXCHANGES = ("nasdaq", "nyse")


def fetch(refresh: bool = False) -> None:
    for repo, (commit, name, sha) in _FILES.items():
        url = f"https://raw.githubusercontent.com/Busineessfree/{repo}/{commit}/{name}"
        download(url, _RAW / name, sha256=sha, refresh=refresh)


def _rows(repo: str):
    with open(_RAW / _FILES[repo][1], encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def _date(v: str | None) -> str | None:
    v = (v or "").strip()[:10]
    return v if re.fullmatch(r"(19|20)\d\d-\d\d-\d\d", v) else None


def _num(v: str | None) -> int | None:
    try:
        x = float(v) if v else 0.0
    except ValueError:
        return None
    return int(x) if x > 0 else None


def _year(v: str | None) -> int | None:
    y = _num(v)
    return y if y and 1800 <= y <= 2026 else None


def _stage(v: str) -> tuple[str, str | None]:
    s = (v or "").strip().lower()
    m = re.fullmatch(r"series ([a-j])", s)
    if m:
        return "venture", m.group(1).upper()
    if s.startswith("pre-series"):
        return "venture", None
    return _STAGES.get(s, ("unknown", None))


def parse() -> dict[str, int]:
    companies: dict[str, dict] = {}
    firms: dict[str, dict] = {}

    def company(dom: str | None, name: str, **extra) -> str | None:
        dom = norm_domain(dom) if dom else None
        key = dom or (f"n:{name_key(name)}" if name_key(name) else None)
        if not key:
            return None
        rec = companies.setdefault(key, {"kind": "company", "key": key, "name": name.strip(),
                                         "domain": dom, "ids": {"domain": dom} if dom else None})
        for k, v in extra.items():
            if v is not None and rec.get(k) is None:
                rec[k] = v
        return key

    def firm(name: str, **extra) -> str | None:
        name = dn.clean(name or "")
        key = name_key(name)
        if not key:
            return None
        rec = firms.setdefault(key, {"kind": "firm", "key": key, "name": name})
        for k, v in extra.items():
            if v is not None and rec.get(k) is None:
                rec[k] = v
        return key

    # Directory first, so its types decide who counts as a person.
    for r in _rows("vc-investor-directory"):
        t = _FIRM_TYPES.get(r["investor_type"])
        if r["investor_type"] == "other" and dn.is_person(dn.clean(r["investor_name"])):
            continue
        dom = norm_domain(r["investor_domain"])
        firm(r["investor_name"], type_hint=t, country=dn.country_iso3(r["hq_country"]),
             city=r["hq_city"] or None, website=f"https://{dom}" if dom else None,
             ids={"domain": dom} if dom else None)

    with StagingWriter(SOURCE) as w:
        seen_rounds: set[str] = set()
        for repo in _FUNDING:
            for r in _rows(repo):
                rid = r["round_id"]
                if rid in seen_rounds:
                    continue
                seen_rounds.add(rid)
                ck = company(r["company_domain"], r["company_name"],
                             country=dn.country_iso3(r["country"]), city=r["city"] or None,
                             category=r["sector"] or None, founded=_year(r["founded_year"]))
                lead = dn.clean(r["lead_investor"] or "")
                if not ck or not lead:
                    continue
                if name_key(lead) not in firms and dn.is_person(lead):
                    continue
                fk = firm(lead)
                if not fk:
                    continue
                rtype, code = _stage(r["stage"])
                w.write({
                    "kind": "investment", "firm_key": fk, "company_key": ck,
                    "date": _date(r["announced_date"]), "round_type": rtype,
                    "round_code": code,
                    "round_amount_usd": _num(r["amount_usd"])
                    if r["amount_status"] in ("verified", "unchecked") else None,
                    "round_key": rid, "lead": True,
                })

        seen_funds: set[str] = set()
        for r in _rows("vc-pe-fund-raises"):
            fk = firm(r["fund_manager"])
            if not fk or r["fund_id"] in seen_funds:
                continue
            seen_funds.add(r["fund_id"])
            dom = norm_domain(r["fund_manager_domain"])
            if dom:
                firms[fk].setdefault("website", f"https://{dom}")
                firms[fk].setdefault("ids", {"domain": dom})
            if firms[fk].get("country") is None:
                firms[fk]["country"] = dn.country_iso3(r["country"])
            year = _year(r["year"])
            w.write({
                "kind": "fund", "key": f"fund:{r['fund_id']}", "firm_key": fk,
                "name": r["fund_name"] or f"{firms[fk]['name']} fund ({year or 'n.d.'})",
                "vintage": year, "fund_type": r["fund_type"] or None,
                "size_usd": _num(r["raised_amount_usd"])
                if r["amount_status"] in ("verified", "unchecked") else None,
            })

        outcomes = []
        for r in _rows("mergers-acquisitions-2019-2026"):
            if r["deal_type"] not in ("acquisition", "merger"):
                continue
            if r["deal_status"] not in ("completed", "announced"):
                continue
            stake = _num(r["stake_pct"])
            if r["stake_pct"] and (stake is None or stake < 50):
                continue
            if not r["target_name"].strip():
                continue
            ck = company(r["target_domain"], r["target_name"],
                         country=dn.country_iso3(r["target_country"]),
                         city=r["target_city"] or None, category=r["sector"] or None)
            if not ck:
                continue
            value = _num(r["deal_value_usd"]) if r["amount_status"] == "verified" else None
            detail = f"{r['deal_type']} by {r['acquirer_name']}" + (
                f" for {value:,} USD" if value else "") + f" ({r['deal_status']})"
            outcomes.append({
                "kind": "outcome", "company_key": ck, "status": "acquired",
                "as_of": META["as_of"], "date": _date(r["announced_date"]),
                "basis": "reported", "detail": detail, "url": r["news_url"] or None,
            })

        for r in _rows("ipo-tracker-2019-2026"):
            if r["listing_status"] != "Completed" or r["ipo_type"] == "SPAC IPO":
                continue
            tick = (r["ticker"] or "").strip().upper()
            us = r["exchange"].lower().startswith(_US_EXCHANGES)
            ck = company(r["company_domain"], r["company_name"],
                         country=dn.country_iso3(r["country"]),
                         category=r["sector"] or None)
            if not ck:
                continue
            if us and re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", tick):
                ids = companies[ck].get("ids") or {}
                ids.setdefault("ticker", tick)
                companies[ck]["ids"] = ids
            outcomes.append({
                "kind": "outcome", "company_key": ck, "status": "ipo",
                "as_of": META["as_of"],
                "date": _date(r["listing_date"]) or _date(r["first_report_date"]),
                "basis": "reported",
                "detail": f"{r['ipo_type']} on {r['exchange'] or 'unknown exchange'}"
                          + (f" ({tick})" if tick else ""),
                "url": r["news_url"] or None,
            })

        for rec in firms.values():
            w.write(rec)
        for rec in companies.values():
            w.write(rec)
        for rec in outcomes:
            w.write(rec)
        return w.counts
