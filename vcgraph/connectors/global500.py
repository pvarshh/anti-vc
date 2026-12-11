"""500 Global (formerly 500 Startups) portfolio directory.

Source: the JSON endpoint that the public portfolio page
(https://500.co/portfolio, a Next.js + Builder.io site) calls from its
``CompaniesTable`` component: ``GET https://500.co/api/startups``. One request
returns every listed company (~2,200) with its legal and business name,
website, country of operation, industries, accelerator batch (e.g. "GA 34"),
500's initial investment date(s) and a ``stage`` label.

Status: ``stage`` is mostly the company's current funding stage (Pre-Seed,
Seed, Series A..D) which is *not* a status and yields no outcome. A few
values are statuses and are reported as such: "Exited" -> acquired (the
site does not split acquisitions from IPOs), "Dissolved" -> closed,
"Active - unknown" -> operating. "Secondary Sale" (500 sold its stake),
"Active fund" and "NA" say nothing about the company and are skipped.

Caveats: the site says the list is "representative examples" and may not
include every investment; failed companies are probably under-represented
(only one is marked Dissolved). Founder names in the response are dropped
before caching.

Terms: robots.txt has no Disallow rules. 500 Global's Terms of Use
(https://500.co/legal#terms-of-use) are silent on automated access but say
"No commercial use, resale, copying or exploitation of material from the
Services is permitted without the express written permission of 500 Global".
"""

from __future__ import annotations

from ..normalize import domain
from ..records import StagingWriter
from ._portfolio import (country, fetched_on, fetched_or_live, get_json, load_json,
                         mark_fetched, raw_dir, save_json)

SOURCE = "500global"
META = {
    "name": "500 Global portfolio",
    "url": "https://500.co/portfolio",
    "license": ("No explicit license; public portfolio page. 500 Global Terms of Use "
                "(https://500.co/legal#terms-of-use) forbid commercial use or copying "
                "without written permission"),
    "as_of": fetched_or_live(SOURCE),
}

_ENDPOINT = "https://500.co/api/startups"
_FIRM_KEY = "500global"

# stage label -> outcome status; other labels are funding stages, not statuses.
_STATUS = {"exited": "acquired", "dissolved": "closed", "active - unknown": "operating"}


def fetch(refresh: bool = False) -> None:
    raw = raw_dir(SOURCE)
    out = raw / "startups.json"
    if out.exists() and (raw / "_fetched.json").exists() and not refresh:
        return
    data = get_json(_ENDPOINT)
    rows = data["res"] if isinstance(data, dict) else data
    for r in rows:  # keep company data only; founder names and logos are not needed
        org = r.get("organization") or {}
        org.pop("positions", None)
        org.pop("imageUrl", None)
    save_json(out, rows)
    mark_fetched(SOURCE, endpoint=_ENDPOINT, companies=len(rows))


def _date(v: str | None) -> str | None:
    d = (v or "")[:10]
    # 1970-01-01 is a placeholder; 500 Startups made its first investments in 2010
    return d if len(d) == 10 and d[:4].isdigit() and int(d[:4]) >= 2009 else None


def parse() -> dict[str, int]:
    rows = load_json(raw_dir(SOURCE) / "startups.json")
    as_of = fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write({
            "kind": "firm", "key": _FIRM_KEY, "name": "500 Global",
            "website": "https://500.co", "type_hint": "accelerator",
            "country": "USA", "city": "San Francisco", "ids": {"domain": "500.co"},
        })
        seen: set[str] = set()
        for r in rows:
            key = str(r["id"])
            if key in seen:
                continue
            seen.add(key)
            org = r.get("organization") or {}
            name = (org.get("businessName") or org.get("name") or "").strip()
            if not name:
                continue
            dom = domain(org.get("companyUrl"))
            inds = [i["name"] for i in r.get("industries") or [] if i.get("name")]
            w.write({
                "kind": "company", "key": key, "name": name, "domain": dom,
                "country": country((org.get("countryOfOperation") or {}).get("name")),
                "category": "|".join(inds) or None,
                "ids": {"domain": dom} if dom else None,
            })
            batched = bool(r.get("batches"))
            dates = sorted({d for d in (_date(i.get("initialInvestDate"))
                                        for i in r.get("investments") or []) if d})
            for n, d in enumerate(dates or [None]):
                w.write({
                    "kind": "investment", "firm_key": _FIRM_KEY, "company_key": key,
                    "date": d,
                    "round_type": "accelerator" if batched and n == 0 else "unknown",
                })
            label = ((r.get("stage") or {}).get("name") or "").strip()
            status = _STATUS.get(label.lower())
            if status:
                w.write({
                    "kind": "outcome", "company_key": key, "status": status,
                    "as_of": as_of, "basis": "reported", "detail": label,
                })
        return w.counts
