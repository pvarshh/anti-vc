"""Pear VC (Palo Alto), a pre-seed and seed venture firm, and its PearX program.

About 230 portfolio companies. Each carries the round(s) Pear invested in
("pear-investment-company": Pre-seed, Seed, Series A) and the company's
current stage ("current-stage-company"): mostly funding stages (Seed ...
Series E), but also Acquired and IPO, which become outcomes. Funding stages
say nothing about whether a company still operates, so they yield none.
Sector tags and the company website (the ``_links_to`` redirect most entries
use) come along; for acquired companies the website is kept only when it
shares a token with the name (it often points at the acquirer).

Endpoints (WordPress REST, the same data the /companies/ page renders):
* https://pear.vc/wp-json/wp/v2/companies?per_page=100&page=N&_fields=...
* https://pear.vc/wp-json/wp/v2/<taxonomy>?per_page=100 for the three
  taxonomies, to turn term ids into names.

robots.txt allows everything with ``Crawl-delay: 10``, which fetch()
honours (about seven requests). pear.vc publishes no terms of use.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "pear"
META = {
    "name": "Pear VC portfolio",
    "url": "https://pear.vc/companies/",
    "license": "No explicit license; public portfolio data (pear.vc publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_API = "https://pear.vc/wp-json/wp/v2/"
_FIELDS = ("id,slug,link,title,meta,pear-investment-company,current-stage-company,"
           "sector-company")
_TAXONOMIES = ("pear-investment-company", "current-stage-company", "sector-company")
_RAW = pf.RAW_DIR / SOURCE
_PAUSE = 10.0  # robots.txt Crawl-delay
_MAX_PAGES = 20
FIRM_KEY = "pear-vc"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Pear VC", "country": "USA",
    "city": "Palo Alto", "website": "https://pear.vc", "type_hint": "vc",
    "ids": {"domain": "pear.vc"},
}
_OUTCOME = {"acquired": "acquired", "ipo": "ipo", "public": "ipo",
            "closed": "closed", "shut down": "closed", "inactive": "closed"}


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _RAW.glob("companies_*.json"):
        old.unlink()
    for n in range(1, _MAX_PAGES + 1):
        try:
            page = pf.get_json(_API + "companies", {"per_page": 100, "page": n,
                                                   "_fields": _FIELDS}, pause=_PAUSE)
        except urllib.error.HTTPError as e:
            if e.code == 400:  # rest_post_invalid_page_number: past the last page
                break
            raise
        if not page:
            break
        pf.save_json(_RAW / f"companies_{n:02d}.json", page)
        if len(page) < 100:
            break
    for tax in _TAXONOMIES:
        terms = pf.get_json(_API + tax, {"per_page": 100, "_fields": "id,name,slug"},
                            pause=_PAUSE)
        pf.save_json(_RAW / f"terms_{tax}.json", terms)
    pf.mark_fetched(SOURCE, endpoint=_API + "companies")


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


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


def _round(term: str) -> tuple[str, str | None]:
    t = term.lower().replace("-", " ").strip()
    if t in ("pre seed", "preseed"):
        return "pre_seed", None
    if t == "seed":
        return "seed", None
    m = re.match(r"series ([a-j])\b", t)
    if m:
        return "venture", m.group(1).upper()
    return "unknown", None


def parse() -> dict[str, int]:
    names: dict[str, dict[int, str]] = {}
    for tax in _TAXONOMIES:
        p = _RAW / f"terms_{tax}.json"
        terms = pf.load_json(p) if p.exists() else []
        names[tax] = {t["id"]: _text(t["name"]) for t in terms}
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for path in sorted(_RAW.glob("companies_*.json")):
            for c in json.loads(path.read_text(encoding="utf-8")):
                key = str(c["id"])
                name = _text((c.get("title") or {}).get("rendered"))
                if key in seen or not name:
                    continue
                seen.add(key)
                meta = c.get("meta") or {}
                link = (meta.get("_links_to") if isinstance(meta, dict) else None) or c.get("link") or ""
                on_pear = "pear.vc/" in link
                dom = None if on_pear else domain(link)
                stages = [names["current-stage-company"].get(i) or "" for i in
                          c.get("current-stage-company") or []]
                if any(s.lower() == "acquired" for s in stages) and not _own_domain(name, dom):
                    dom = None  # an acquired company's link may point at its acquirer
                sectors = [names["sector-company"].get(i) for i in c.get("sector-company") or []]
                w.write({
                    "kind": "company", "key": key, "name": name, "domain": dom,
                    "category": ", ".join(s for s in sectors if s) or None,
                    "ids": {"domain": dom} if dom else None,
                })
                rounds = [names["pear-investment-company"].get(i) for i in
                          c.get("pear-investment-company") or []]
                rounds = [r for r in rounds if r] or [None]
                done: set[tuple] = set()
                for r in rounds:
                    rt, code = _round(r) if r else ("unknown", None)
                    if (rt, code) in done:
                        continue
                    done.add((rt, code))
                    w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                             "round_type": rt, "round_code": code})
                for i in c.get("current-stage-company") or []:
                    label = names["current-stage-company"].get(i)
                    status = _OUTCOME.get((label or "").lower())
                    if status:
                        w.write({
                            "kind": "outcome", "company_key": key, "status": status,
                            "as_of": as_of, "basis": "reported", "detail": label,
                            "url": link if on_pear else None,
                        })
                        break
        return w.counts
