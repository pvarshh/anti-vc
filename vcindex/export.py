"""Write site/data/vcindex.json: the index plus enough of the graph to explain
every number (which companies died, who else backed them, where each fact
came from)."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

from vcgraph.connectors import curated
from vcgraph.normalize import name_key
from vcgraph.resolve import DB_PATH
from vcgraph.records import ROOT

from . import stats
from .index import MODES, compute

OUT = ROOT / "site" / "data" / "vcindex.json"

NORTH_AMERICA = {"USA", "CAN"}
EUROPE = {"GBR", "DEU", "FRA", "ESP", "ITA", "NLD", "SWE", "CHE", "IRL", "FIN", "DNK", "NOR", "BEL",
          "AUT", "PRT", "POL", "CZE", "EST", "LTU", "LVA", "UKR", "RUS", "GRC", "HUN", "ROU", "BGR",
          "LUX", "ISL", "CYP", "MLT", "SVN", "SVK", "HRV", "SRB", "BLR", "MCO", "LIE", "GIB", "IMN",
          "JEY", "GGY"}
ASIA_PACIFIC = {"CHN", "IND", "JPN", "KOR", "SGP", "HKG", "TWN", "IDN", "MYS", "THA", "VNM", "PHL",
                "AUS", "NZL", "PAK", "BGD", "LKA", "NPL", "KHM", "MMR", "MNG", "KAZ"}


_RANK = {"dead": 0, "acquired": 1, "moved": 2, "alive": 3}


def region(country: str | None) -> str:
    if not country:
        return "unknown"
    if country in NORTH_AMERICA:
        return "na"
    if country in EUROPE:
        return "eu"
    if country in ASIA_PACIFIC:
        return "ap"
    return "row"
MIN_PORTFOLIO = 5
GRAVEYARD_SIZE = 400


def _r(x: float | None, nd: int = 3):
    return None if x is None else round(x, nd)


def build(db_path: Path = DB_PATH, out: Path = OUT) -> dict:
    db = sqlite3.connect(db_path)
    db.execute("PRAGMA temp_store = MEMORY")  # sorts and temp tables in memory, not beside the graph
    res = compute(db)
    firms = {fid: dict(name=n, type=t, country=c, sources=s) for fid, n, t, c, s in
             db.execute("SELECT id, name, type, country, sources FROM firm")}
    status = {cid: dict(status=s, basis=b, source=src, date=d, reported=rs) for cid, s, b, src, d, rs in
              db.execute("SELECT company_id, status, basis, source, date, reported_status FROM company_status")}
    company = {cid: dict(name=n, country=c, category=(cat or "").split("|")[0] or None,
                         total=ft, domain=dom, founded=fo)
               for cid, n, c, cat, ft, dom, fo in
               db.execute("SELECT id, name, country, category, funding_total_usd, domain, founded FROM company")}

    # funds each manager has filed for: (count, first vintage)
    funds = {fid: (n, v) for fid, n, v in
             db.execute("SELECT firm_id, COUNT(*), MIN(vintage) FROM fund WHERE firm_id IS NOT NULL GROUP BY 1")}

    # our own website check: verdict and evidence per company
    checked: dict[str, tuple[str, str]] = {}
    for cid, st, detail in db.execute("SELECT company_id, status, detail FROM outcome WHERE source = 'websites'"):
        d = (detail or "").removeprefix("website check: ")
        v = ("dead" if st in ("closed", "presumed_closed") else "acquired" if st == "acquired"
             else "moved" if d.startswith("redirects") else "alive")
        # a company with several domains: any live site outranks a dead old one
        if cid not in checked or _RANK[v] > _RANK[checked[cid][0]]:
            checked[cid] = (v, d)

    co_index: dict[str, int] = {}
    co_rows: list[list] = []

    def co(cid: str) -> int:
        if cid not in co_index:
            c, s = company[cid], status.get(cid, {})
            co_index[cid] = len(co_rows)
            co_rows.append([c["name"], c["country"], c["category"],
                            int(c["total"]) if c["total"] else None,
                            s.get("status", "operating"), s.get("basis"), s.get("source"),
                            c["domain"], (s.get("date") or "")[:4] or None,
                            s.get("reported"), checked.get(cid, (None, None))[0],
                            checked.get(cid, (None, None))[1]])
        return co_index[cid]

    # YC's register: each company's batch year, and the share of each batch now dead
    yc_id = next((fid for fid, f in firms.items() if f["name"] == "Y Combinator" and "yc" in (f["sources"] or "")), None)
    yc_year = {h.company_id: h.year for h in res["holdings"].get(yc_id, []) if h.year}
    batch_n, batch_d = Counter(), Counter()
    for h in res["holdings"].get(yc_id, []):
        if h.year:
            batch_n[h.year] += 1
            batch_d[h.year] += h.reported_status == "closed"
    batch_rate = {y: batch_d[y] / batch_n[y] for y in batch_n if batch_n[y] >= 20}

    def is_dead(h) -> bool:
        # the company's settled status: an acquisition or IPO before it shut down was an exit;
        # and never a company whose site we found live, whatever an old record says
        return (h.status in ("closed", "presumed_closed")
                and checked.get(h.company_id, ("",))[0] not in ("alive", "moved"))

    def yc_oe(hs) -> tuple[int, float, int]:
        ys = [(h, yc_year.get(h.company_id) or h.year) for h in hs if h.tracker == "yc"]
        ys = [(h, y) for h, y in ys if y in batch_rate]
        return sum(h.reported_status == "closed" for h, _ in ys), sum(batch_rate[y] for _, y in ys), len(ys)

    def page_stats(fid: str) -> dict:
        """What the firm's own website shows: dead companies it still lists; how
        many deaths its listed YC companies should show but don't; and, from
        archived copies, how many of the companies it took down were dead."""
        ph = res["page_holdings"].get(fid, [])
        now = [h for h in ph if h.on_page]
        gone = [h for h in ph if h.removed]
        chk = [h for h in now if h.company_id in checked or h.tracker == "yc"]
        dead = [h for h in chk if is_dead(h)]
        o, e, n = yc_oe(now)
        # the firm may simply pick better YC companies than average: scale the
        # expectation by how its YC picks in public records have fared
        ro, re_, rn = yc_oe(res["holdings"].get(fid, []))
        pick = (ro + 3) / (re_ + 3)
        e_adj = e * pick
        gchk = [h for h in gone if h.company_id in checked or h.tracker == "yc"]
        return {"listed": len(now), "checked": len(chk), "dead": dead,
                "hid": [o, round(e_adj, 2), round(stats.poisson_cdf(o, e_adj), 6), n, round(e, 2), rn, round(pick, 2)] if n >= 10 else None,
                "gone": [len(gone), len(gchk), sum(map(is_dead, gchk))] if gone else None}

    pages = {fid: page_stats(fid) for fid, hs in res["page_holdings"].items() if len(hs) >= 10}
    firm_ids = [fid for fid in firms if res["firms"].get(fid, {}).get("n", 0) >= MIN_PORTFOLIO
                or (fid in pages and pages[fid]["checked"] >= 10)]
    firm_ids.sort(key=lambda f: -(res["firms"].get(f) or {}).get("reported", {}).get("mean", 0))
    f_index = {fid: i for i, fid in enumerate(firm_ids)}

    # curated collapses, linked to firms by name
    by_name = defaultdict(list)
    for fid, f in firms.items():
        by_name[name_key(f["name"])].append(fid)
    blowups = []
    shame: dict[str, list[int]] = defaultdict(list)
    for bi, e in enumerate(curated.load()):
        invs = []
        for inv in e.get("investors", []):
            fids = by_name.get(name_key(inv["name"]), [])
            fid = fids[0] if fids else None
            if fid and not e.get("investors_exited_before"):
                shame[fid].append(bi)
            invs.append([inv["name"], f_index.get(fid) if fid else None, inv.get("source")])
        blowups.append({**{k: e.get(k) for k in ("company", "country", "founded", "collapsed",
                                                  "outcome", "raised_usd", "peak_valuation_usd",
                                                  "summary", "note", "sources")}, "investors": invs})

    rows = []
    empty = {"n": 0, **{k: {"o": 0, "e": 0, "mean": None, "lo": None, "hi": None, "p_worse": None}
                        for k in (*MODES, "exits")}}
    for fid in firm_ids:
        m, f = res["firms"].get(fid) or empty, firms[fid]
        hs = res["holdings"].get(fid, [])
        years = [h.year for h in hs if h.year]
        dead_r = [h for h in hs if h.reported_status == "closed"]
        dead_b = [h for h in hs if h.status == "presumed_closed" and h.reported_status not in ("ipo", "acquired", "closed")]
        wins = [h for h in hs if h.status in ("ipo", "acquired")]
        cap = lambda lst: sum(company[h.company_id]["total"] or 0 for h in lst)
        regs = Counter(region(h.country) for h in hs if h.country)
        reg = regs.most_common(1)[0][0] if regs else region(f["country"])
        packed = {}
        for mode in MODES:
            p = m[mode]
            packed[mode[0]] = [p["o"], _r(p["e"], 2), _r(p["mean"]), _r(p["lo"]), _r(p["hi"]), _r(p["p_worse"], 4)]
        pg = pages.get(fid)
        x = m["exits"]
        rows.append({
            "id": fid, "name": f["name"], "type": f["type"], "country": f["country"], "reg": reg,
            "src": f["sources"], "n": m["n"], "y": [min(years), max(years)] if years else None,
            **packed, "x": [x["o"], _r(x["e"], 2), _r(x["mean"])],
            "cap": [int(cap(dead_r)), int(cap(dead_r) + cap(dead_b))],
            "dead": [[co(h.company_id), h.year, h.stage] for h in
                     sorted(dead_r + dead_b, key=lambda h: -(company[h.company_id]["total"] or 0))],
            "wins": [co(h.company_id) for h in
                     sorted(wins, key=lambda h: -(company[h.company_id]["total"] or 0))[:60]],
            "nwins": len(wins),
            "shame": shame.get(fid, []),
            "trk": round(sum(h.tracker != "untracked" for h in hs) / len(hs), 3) if hs else 0,
            "nl": res["listed"].get(fid, 0),
            "pg": [pg["listed"], pg["checked"], len(pg["dead"])] if pg else None,
            "gone": pg["gone"] if pg else None,
            "pgdead": [co(h.company_id) for h in sorted(pg["dead"], key=lambda h: -(company[h.company_id]["total"] or 0))] if pg else [],
            "hid": pg["hid"] if pg else None,
            "funds": list(funds[fid]) if fid in funds else None,
        })

    # every other investor in the graph, so search finds firms too small to rank,
    # and every fund manager in SEC filings (Form D, Form ADV), deals or not
    directory = []
    for fid, f in firms.items():
        if fid in f_index:
            continue
        hs = res["holdings"].get(fid, [])
        nl = res["listed"].get(fid, 0)
        fu = funds.get(fid)
        if not hs and not nl and not fu:
            continue
        directory.append([f["name"], f["type"], f["country"], len(hs),
                          sum(h.tracker != "untracked" for h in hs), f["sources"], nl,
                          *(fu or (0, None))])
    directory.sort(key=lambda r: -(r[3] + r[6]))

    # graveyard: biggest reported deaths, with every institutional backer
    backers = defaultdict(set)
    for fid, cid in db.execute("SELECT DISTINCT firm_id, company_id FROM investment"):
        backers[cid].add(fid)
    # only venture-backed companies: a dissolved conglomerate in Wikidata is no startup failure
    dead = [cid for cid, s in status.items() if s["reported"] == "closed" and company[cid]["total"]
            and any(f in f_index for f in backers[cid])]
    dead.sort(key=lambda c: -company[c]["total"])
    graveyard = [[co(cid), sorted((f_index[f] for f in backers[cid] if f in f_index))]
                 for cid in dead[:GRAVEYARD_SIZE]]

    max_e = max((r["r"][1] for r in rows), default=10)
    grid = [0.3 * (max(max_e, 1) * 1.5 / 0.3) ** (i / 120) for i in range(121)]
    funnel = [[_r(p["e"], 3), _r(p["q0.025"]), _r(p["q0.975"]), _r(p["q0.001"]), _r(p["q0.999"])]
              for p in stats.funnel(grid)]

    sources = [dict(zip(("id", "name", "url", "license", "as_of", "firms", "companies",
                         "investments", "outcomes", "funds"), row))
               for row in db.execute("SELECT * FROM source ORDER BY investments DESC")]
    totals = {k: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for k, t in
              (("firms", "firm"), ("companies", "company"), ("investments", "investment"),
               ("outcomes", "outcome"), ("funds", "fund"))}
    totals["countries"] = db.execute("SELECT COUNT(DISTINCT country) FROM firm WHERE country IS NOT NULL").fetchone()[0]
    status_counts = dict(db.execute("SELECT status, COUNT(*) FROM company_status GROUP BY 1"))
    # outside identifiers the graph translates between, e.g. a domain to a SEC filer number
    ids = dict(db.execute("SELECT scheme, COUNT(*) FROM (SELECT scheme FROM company_ref UNION ALL "
                          "SELECT scheme FROM firm_ref) WHERE scheme IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"))
    web_raw = ROOT / "data" / "raw" / "websites" / "results.json"
    web = json.loads(web_raw.read_text()) if web_raw.exists() else {}
    web_counts = Counter(r.get("v") for r in web.values())
    web_why = Counter(r.get("why") for r in web.values() if r.get("v") == "dead")
    web_dates = sorted({r.get("checked") for r in web.values() if r.get("checked")})

    doc = {
        "meta": {"built_at": time.strftime("%Y-%m-%d"), "alpha": {k: _r(v) for k, v in res["alpha"].items()},
                 "fit_pool": res["fit_pool"], "totals": totals, "status_counts": status_counts,
                 "sources": sources, "country_multipliers": res["country_multipliers"],
                 "min_portfolio": MIN_PORTFOLIO, "ids": ids, "trackers": {k: _r(v) for k, v in res["trackers"].items()},
                 "web": {"checked": len(web), "verdicts": dict(web_counts), "dead_why": dict(web_why),
                         "dates": [web_dates[0], web_dates[-1]] if web_dates else None},
                 "yc_batches": {str(y): [batch_n[y], batch_d[y]] for y in sorted(batch_n)}},
        "firms": rows, "directory": directory, "companies": co_rows, "graveyard": graveyard,
        "blowups": blowups, "funnel": funnel,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    db.close()
    return {"firms": len(rows), "directory": len(directory), "companies": len(co_rows), "graveyard": len(graveyard),
            "blowups": len(blowups), "bytes": out.stat().st_size}


if __name__ == "__main__":
    print(build())
