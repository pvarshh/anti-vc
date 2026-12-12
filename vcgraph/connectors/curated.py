"""Hand-curated, sourced collapses of venture-backed companies (2016 onward),
from data/curated/blowups.json. Every investor named there carries the URL of
a source that names it as an investor."""

from __future__ import annotations

import json

from ..normalize import name_key
from ..records import ROOT, StagingWriter

SOURCE = "curated"
META = {
    "name": "VC Index curated failures",
    "url": "data/curated/blowups.json",
    "license": "Compiled from cited public reporting",
    "as_of": None,
}
PATH = ROOT / "data" / "curated" / "blowups.json"

# outcome field in blowups.json -> graph status
_STATUS = {"bankruptcy": "closed", "shutdown": "closed", "fraud_collapse": "closed",
           "delisted_collapse": "closed", "fire_sale": "acquired"}


def fetch(refresh: bool = False) -> None:
    """Nothing to download: the file is maintained in the repo."""


def load() -> list[dict]:
    return json.loads(PATH.read_text()) if PATH.exists() else []


def parse() -> dict[str, int]:
    entries = load()
    with StagingWriter(SOURCE) as w:
        firms: dict[str, str] = {}
        for e in entries:
            key = name_key(e["company"]) or e["company"]
            dom = e.get("domain")
            w.write({"kind": "company", "key": key, "name": e["company"], "domain": dom,
                     "ids": {"domain": dom} if dom else {},
                     "country": e.get("country"), "founded": e.get("founded"),
                     "funding_total_usd": e.get("raised_usd")})
            year = e.get("collapsed")
            exited = e.get("investors_exited_before")
            if exited:
                # Backers were bought out before the collapse: an exit for them.
                w.write({"kind": "outcome", "company_key": key, "status": "acquired",
                         "as_of": str(year or exited), "date": str(exited), "basis": "reported",
                         "detail": e.get("note"), "url": (e.get("sources") or [None])[0]})
            elif e.get("outcome") != "delisted_collapse":
                # A delisted company went public first and may still operate: no death.
                w.write({"kind": "outcome", "company_key": key,
                         "status": _STATUS.get(e.get("outcome"), "closed"),
                         "as_of": str(year) if year else "2026", "date": str(year) if year else None,
                         "basis": "reported", "detail": e.get("summary"),
                         "url": (e.get("sources") or [None])[0]})
            for inv in e.get("investors", []):
                fk = name_key(inv["name"])
                if fk not in firms:
                    firms[fk] = inv["name"]
                    w.write({"kind": "firm", "key": fk, "name": inv["name"]})
                w.write({"kind": "investment", "firm_key": fk, "company_key": key})
        return w.counts
