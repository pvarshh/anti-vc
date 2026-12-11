"""Plug and Play Tech Center: startups featured on its portfolio pages.

Source: two server-rendered pages of the Angular + Magnolia site,
https://www.plugandplaytechcenter.com/venture-capital/startup-portfolio and
https://www.plugandplaytechcenter.com/innovation-services/startups/our-startups.
Each page embeds the content-API responses it was rendered from in its
``<script id="ng-state">`` JSON; that JSON is cached and every
``mt:startup`` node in it is read (title, website, country, industries and
the flags ``startupExit``, ``startupUnicorn``, ``startupAccelerated``,
``startupPortfolio``).

Coverage: only ~50 startups, mostly the "Our Unicorns" carousel and other
featured companies, so the sample is heavily survivor-biased. The full
directory (~2,600 startups) is served page by page from the Magnolia REST
delivery API (``/.rest/delivery/startups/v1``, on public.dxp.playbook.vc);
the site's robots.txt disallows ``/.rest/`` for all agents, so it is not used.

Status: ``startupExit: true`` -> acquired (the site does not separate IPOs
from acquisitions). ``false`` is not a status and yields no outcome.
Investments are written only for startups flagged as accelerated (round type
accelerator) or as Plug and Play portfolio companies (round type unknown).

Terms: the Legal Notice (https://www.plugandplaytechcenter.com/compliance/legal-notice)
is silent on automated access; it allows viewing and a private copy "solely
and exclusively for personal and private use; its use for commercial purposes
is strictly prohibited".
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterator

from ..normalize import domain
from ..records import StagingWriter
from ._portfolio import (country, fetched_on, fetched_or_live, get, load_json, mark_fetched,
                         raw_dir, save_json)

SOURCE = "plugandplay"
META = {
    "name": "Plug and Play Tech Center featured startups",
    "url": "https://www.plugandplaytechcenter.com/venture-capital/startup-portfolio",
    "license": ("No explicit license; public pages. Plug and Play Legal Notice "
                "(https://www.plugandplaytechcenter.com/compliance/legal-notice) allows "
                "personal, private copies only; commercial use prohibited"),
    "as_of": fetched_or_live(SOURCE),
}

_BASE = "https://www.plugandplaytechcenter.com"
_PAGES = {
    "startup-portfolio": _BASE + "/venture-capital/startup-portfolio",
    "our-startups": _BASE + "/innovation-services/startups/our-startups",
}
_FIRM_KEY = "plugandplay"
_STATE = re.compile(r'<script id="ng-state" type="application/json">(.*?)</script>', re.S)


def fetch(refresh: bool = False) -> None:
    raw = raw_dir(SOURCE)
    outs = {name: raw / f"{name}.state.json" for name in _PAGES}
    if all(p.exists() for p in outs.values()) and (raw / "_fetched.json").exists() and not refresh:
        return
    for name, url in _PAGES.items():
        page = get(url).decode("utf-8")
        m = _STATE.search(page)
        if not m:
            raise RuntimeError(f"no ng-state JSON in {url}")
        save_json(outs[name], json.loads(m.group(1)))
    mark_fetched(SOURCE, endpoint=" ".join(_PAGES.values()))


def _nodes(obj: Any, node_type: str) -> Iterator[dict]:
    if isinstance(obj, dict):
        if obj.get("@nodeType") == node_type:
            yield obj
        for v in obj.values():
            yield from _nodes(v, node_type)
    elif isinstance(obj, list):
        for v in obj:
            yield from _nodes(v, node_type)


def parse() -> dict[str, int]:
    raw = raw_dir(SOURCE)
    as_of = fetched_on(SOURCE)
    states = [load_json(raw / f"{name}.state.json") for name in _PAGES]
    industries: dict[str, str] = {}
    startups: dict[str, dict] = {}
    for st in states:
        for ind in _nodes(st, "mt:industries"):
            if ind.get("@id") and ind.get("industryTitle"):
                industries[ind["@id"]] = ind["industryTitle"]
        for s in _nodes(st, "mt:startup"):
            startups.setdefault(s["@name"], s)

    with StagingWriter(SOURCE) as w:
        w.write({
            "kind": "firm", "key": _FIRM_KEY, "name": "Plug and Play Tech Center",
            "website": _BASE, "type_hint": "accelerator", "country": "USA",
            "city": "Sunnyvale", "ids": {"domain": "plugandplaytechcenter.com"},
        })
        for key, s in sorted(startups.items()):
            name = (s.get("startupTitle") or "").strip()
            if not name:
                continue
            dom = domain(s.get("startupWebsite"))
            main = (s.get("startupMainIndustry") or {}).get("industryTitle")
            cats = [main] if main else []
            for iid in (s.get("startupIndustriesList-search") or "").split(","):
                t = industries.get(iid.strip())
                if t and t not in cats:
                    cats.append(t)
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": country((s.get("startupCountry") or {}).get("countryName")),
                "category": "|".join(cats) or None,
                "ids": {"domain": dom} if dom else None,
            })
            if s.get("startupAccelerated") or s.get("startupPortfolio"):
                w.write({
                    "kind": "investment", "firm_key": _FIRM_KEY, "company_key": key,
                    "round_type": "accelerator" if s.get("startupAccelerated") else "unknown",
                })
            if s.get("startupExit") is True:
                w.write({
                    "kind": "outcome", "company_key": key, "status": "acquired",
                    "as_of": as_of, "basis": "reported", "detail": "Exit",
                    "url": f"{_BASE}/startup/{key}",
                })
        return w.counts
