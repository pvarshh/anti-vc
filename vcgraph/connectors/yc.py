"""Y Combinator company directory, via the yc-oss public mirror.

Every company YC has funded (about 6,400 since 2005) with its batch, website,
location, industry and YC's own status label: Active, Inactive, Acquired or
Public. Inactive companies stay listed, so this is not survivor-biased.

Endpoint: https://yc-oss.github.io/api/companies/all.json, a daily GitHub
Pages copy of the Algolia index behind ycombinator.com/companies
(https://github.com/yc-oss/api). We read the mirror, not YC's site, because
YC's Terms of Use (https://www.ycombinator.com/legal) forbid "data mining,
robots, scraping or similar data gathering or extraction methods" on the site
itself. The mirror reproduces the index's fields unchanged.

Status mapping: Active -> operating, Inactive -> closed, Acquired -> acquired,
Public -> ipo. as_of is the mirror's ``last_updated`` date, which is when the
labels were read from YC.
"""

from __future__ import annotations

import json
from urllib.parse import urlsplit

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "yc"
META = {
    "name": "Y Combinator company directory (yc-oss mirror)",
    "url": "https://www.ycombinator.com/companies",
    "license": "No explicit license; YC directory data republished by "
               "github.com/yc-oss/api (YC terms: ycombinator.com/legal)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_BASE = "https://yc-oss.github.io/api"
_RAW = pf.RAW_DIR / SOURCE

FIRM_KEY = "y-combinator"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Y Combinator", "country": "USA",
    "city": "San Francisco", "website": "https://www.ycombinator.com",
    "type_hint": "accelerator", "founded": 2005, "ids": {"domain": "ycombinator.com"},
}

_STATUS = {"Active": "operating", "Inactive": "closed", "Acquired": "acquired",
           "Public": "ipo"}

# Month each batch starts: "Winter 2012" -> 2012-01.
_SEASON_MONTH = {"winter": "01", "spring": "04", "summer": "06", "fall": "09"}


def fetch(refresh: bool = False) -> None:
    companies = _RAW / "companies.json"
    if companies.exists() and (_RAW / "_fetched.json").exists() and not refresh:
        return
    meta = json.loads(pf.get(f"{_BASE}/meta.json"))
    body = pf.get(f"{_BASE}/companies/all.json")
    rows = json.loads(body)  # fail before overwriting the cache if it is not JSON
    if not isinstance(rows, list) or len(rows) < 1000:
        raise RuntimeError(f"unexpected yc-oss payload: {type(rows).__name__} of {len(rows)}")
    pf.save_json(_RAW / "meta.json", meta)
    pf.save_json(companies, rows)
    pf.mark_fetched(SOURCE, endpoint=f"{_BASE}/companies/all.json",
                    mirror_last_updated=meta.get("last_updated"))


def _domain(website: str | None) -> str | None:
    """Company domain, or None when the 'website' is a page on a directory
    (a YC profile, a Product Hunt post) rather than the company's own site."""
    dom = domain(website)
    if dom == "ycombinator.com":
        return None
    if dom == "producthunt.com" and urlsplit(website or "").path.strip("/"):
        return None
    return dom


def _batch_date(batch: str | None) -> str | None:
    parts = (batch or "").split()
    if len(parts) != 2 or not parts[1].isdigit() or parts[0].lower() not in _SEASON_MONTH:
        return None
    return f"{parts[1]}-{_SEASON_MONTH[parts[0].lower()]}"


def _location(c: dict) -> tuple[str | None, str | None]:
    city, iso = pf.split_location(c.get("all_locations"))
    if iso is None:
        for region in c.get("regions") or []:
            iso = pf.country(region)
            if iso:
                break
    return city, iso


def _category(c: dict) -> str | None:
    sub = c.get("subindustry") or ""
    if sub and sub != "Unspecified":
        return sub.replace(" -> ", " / ")
    ind = c.get("industry")
    return ind if ind and ind != "Unspecified" else None


def _as_of() -> str:
    mirror = (pf.load_json(_RAW / "_fetched.json").get("mirror_last_updated") or "")[:10]
    fetched = pf.fetched_on(SOURCE)
    return mirror if len(mirror) == 10 and mirror <= fetched else fetched


def parse() -> dict[str, int]:
    rows = pf.load_json(_RAW / "companies.json")
    as_of = _as_of()
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for c in rows:
            key = c.get("slug") or str(c.get("id") or "")
            name = (c.get("name") or "").strip()
            if not key or not name or key in seen or key == FIRM_KEY:
                continue  # FIRM_KEY: the directory lists YC itself
            seen.add(key)
            dom = _domain(c.get("website"))
            ids = {"yc": key}
            if dom:
                ids["domain"] = dom
            city, iso = _location(c)
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": iso, "city": city, "category": _category(c), "ids": ids,
            })
            w.write({
                "kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                "date": _batch_date(c.get("batch")), "round_type": "accelerator",
            })
            status = _STATUS.get(c.get("status") or "")
            if status:
                w.write({
                    "kind": "outcome", "company_key": key, "status": status,
                    "as_of": as_of, "basis": "reported",
                    "detail": f"YC status: {c['status']}",
                    "url": c.get("url") or f"https://www.ycombinator.com/companies/{key}",
                })
        return w.counts
