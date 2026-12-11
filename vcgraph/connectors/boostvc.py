"""Boost VC (San Mateo), a pre-seed investor that runs the Boost VC
accelerator/fellowship for "sci-fi" founders (space, bio, climate, robotics,
crypto, AI, VR/AR).

About 270 portfolio companies with website, location, category and the year
Boost invested. A "Website Exited" flag marks companies Boost lists as exited;
those become "acquired" outcomes with detail "Exited" (the flag does not
distinguish sales from IPOs: Coinbase, for one, is flagged). Unflagged
companies get no outcome. An exited company's website often points at its
acquirer (yotpo.com for Swell), so its domain is kept only when it shares a
token with the company name.

Endpoint: the portfolio page (https://www.boost.vc/portfolio) loads its data
from Boost's own JSON proxy, whose URL fetch() reads from the page:
https://boost-be-boosts-projects-a928d631.vercel.app/api/airtable (records of
Airtable-style ``fields``; one request). Neither host's robots.txt disallows
it (boost.vc's is empty, the proxy has none); Boost publishes no terms of use.
"""

from __future__ import annotations

import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "boostvc"
META = {
    "name": "Boost VC portfolio",
    "url": "https://www.boost.vc/portfolio",
    "license": "No explicit license; public portfolio data (boost.vc publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_PAGE = "https://www.boost.vc/portfolio"
_API_FALLBACK = "https://boost-be-boosts-projects-a928d631.vercel.app/api/airtable"
_RAW = pf.RAW_DIR / SOURCE
FIRM_KEY = "boost-vc"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Boost VC", "country": "USA",
    "city": "San Mateo", "website": "https://www.boost.vc", "type_hint": "accelerator",
    "ids": {"domain": "boost.vc"},
}


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    page = pf.get(_PAGE).decode("utf-8", "replace")
    m = re.search(r"fetch\(\s*['\"](https://[^'\"]+/api/airtable[^'\"]*)['\"]", page)
    api = m.group(1) if m else _API_FALLBACK
    data = pf.get_json(api)
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise RuntimeError("Boost VC API returned no records; format changed?")
    pf.save_json(_RAW / "companies.json", data)
    pf.mark_fetched(SOURCE, endpoint=api, page=_PAGE)


# Words too generic to tie a company name to a domain.
_GENERIC = {
    "the", "and", "inc", "labs", "lab", "tech", "technology", "technologies", "health",
    "healthcare", "security", "systems", "system", "software", "solutions", "group",
    "global", "network", "networks", "data", "apps", "care", "company", "therapeutics",
    "medical", "energy", "robotics", "digital", "media", "studio", "studios", "games",
    "capital", "financial", "finance", "cloud", "mobile", "online", "services",
    "partners", "ventures", "analytics", "insights", "platform",
}


def _own_domain(name: str, dom: str | None) -> bool:
    """False when the website shares nothing with the company name: for an
    acquired company that is usually the acquirer's site (e.g. ibm.com)."""
    if not dom:
        return False
    host = re.sub(r"[^a-z0-9]", "", ".".join(dom.split(".")[:-1]))
    flat = re.sub(r"[^a-z0-9]", "", name.lower())
    if not host or not flat:
        return False
    if flat in host or (len(host) >= 4 and host in flat):
        return True
    return any(t in host for t in re.findall(r"[a-z0-9]+", name.lower())
               if len(t) >= 4 and t not in _GENERIC)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _str(v) -> str:
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v if x)
    return " ".join(str(v or "").split())


def parse() -> dict[str, int]:
    data = pf.load_json(_RAW / "companies.json")
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for rec in data["records"]:
            f = rec.get("fields") or {}
            name = _str(f.get("Name"))
            if not name:
                continue
            key = rec.get("id") or _slug(name) or name
            if key in seen:
                n = 2
                while f"{key}-{n}" in seen:
                    n += 1
                key = f"{key}-{n}"
            seen.add(key)
            dom = domain(_str(f.get("Website")))
            exited = _str(f.get("Website Exited")).lower() in ("yes", "true", "1")
            if exited and not _own_domain(name, dom):
                dom = None  # an exited company's link often points at its acquirer
            city, ctry = pf.split_location(_str(f.get("Website Location")) or None)
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": ctry, "city": city,
                "category": _str(f.get("Website Category")) or None,
                "ids": {"domain": dom} if dom else None,
            })
            year = f.get("Year Invested")
            year = year if isinstance(year, int) and 2000 <= year <= 2100 else None
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                     "date": str(year) if year else None, "round_type": "accelerator"})
            if exited:
                w.write({
                    "kind": "outcome", "company_key": key, "status": "acquired",
                    "as_of": as_of, "basis": "reported", "detail": "Exited",
                })
        return w.counts
