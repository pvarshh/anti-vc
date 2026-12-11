"""Read-only JSON API over data/vcgraph.sqlite — the "Plaid for VCs" surface.

    python3 -m vcgraph.api [--port 8710] [--host 127.0.0.1]

GET /v1/sources                          every source, its license and counts
GET /v1/lookup?scheme=domain&value=x.com resolve an outside identifier to graph ids
GET /v1/firms?q=&type=&country=&limit=&offset=
GET /v1/firms/{id}                       firm, its identifiers in each source, portfolio summary, funds
GET /v1/firms/{id}/investments?status=&limit=&offset=
GET /v1/companies?q=&domain=&limit=&offset=
GET /v1/companies/{id}                   company, identifiers, investors, every outcome with its source
GET /v1/index?type=venture&min=25&mode=reported&limit=
                                         Anti-VC Index rows (from site/data/antivc.json);
                                         type is venture (default), all, or a comma list

Every fact carries the source it came from. Responses are JSON; errors are
{"error": "..."} with a 4xx status.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .records import ID_SCHEMES, ROOT
from .resolve import DB_PATH

INDEX_PATH = ROOT / "site" / "data" / "antivc.json"
MAX_LIMIT = 500
VENTURE_TYPES = {"vc", "corporate_vc", "private_equity", "sovereign", "family_office",
                 "hedge_fund", "asset_manager", "unknown"}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _db() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise ApiError(503, "graph not built: run python3 -m vcgraph all")
    db = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _rows(cur) -> list[dict]:
    return [dict(r) for r in cur]


def _page(q: dict) -> tuple[int, int]:
    try:
        limit = min(MAX_LIMIT, max(1, int(q.get("limit", 50))))
        offset = max(0, int(q.get("offset", 0)))
    except ValueError:
        raise ApiError(400, "limit and offset must be integers")
    return limit, offset


def sources(db, q):
    return {"sources": _rows(db.execute("SELECT * FROM source ORDER BY investments DESC"))}


def lookup(db, q):
    scheme, value = q.get("scheme"), (q.get("value") or "").strip().lower()
    if scheme not in ID_SCHEMES or not value:
        raise ApiError(400, f"scheme must be one of {list(ID_SCHEMES)} and value non-empty")
    firms = _rows(db.execute(
        "SELECT DISTINCT firm_id AS id, source FROM firm_ref WHERE scheme=? AND lower(value)=?",
        (scheme, value)))
    cos = _rows(db.execute(
        "SELECT DISTINCT company_id AS id, source FROM company_ref WHERE scheme=? AND lower(value)=?",
        (scheme, value)))
    if scheme == "domain":
        cos += _rows(db.execute("SELECT id, 'graph' AS source FROM company WHERE domain=?", (value,)))
    return {"firms": firms, "companies": cos}


def firms(db, q):
    limit, offset = _page(q)
    where, args = [], []
    if q.get("q"):
        where.append("name LIKE ?")
        args.append(f"%{q['q']}%")
    for col in ("type", "country"):
        if q.get(col):
            where.append(f"{col}=?")
            args.append(q[col])
    sql = "SELECT f.*, (SELECT COUNT(DISTINCT company_id) FROM investment i WHERE i.firm_id=f.id) AS portfolio FROM firm f"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY portfolio DESC LIMIT ? OFFSET ?"
    return {"firms": _rows(db.execute(sql, (*args, limit, offset))), "limit": limit, "offset": offset}


def firm(db, fid):
    f = db.execute("SELECT * FROM firm WHERE id=?", (fid,)).fetchone()
    if not f:
        raise ApiError(404, "no such firm")
    refs = _rows(db.execute("SELECT source, key, name, scheme, value FROM firm_ref WHERE firm_id=?", (fid,)))
    status = dict(db.execute(
        """SELECT COALESCE(s.status,'unknown'), COUNT(DISTINCT i.company_id) FROM investment i
           LEFT JOIN company_status s ON s.company_id=i.company_id WHERE i.firm_id=? GROUP BY 1""", (fid,)).fetchall())
    funds = _rows(db.execute("SELECT id, name, vintage, size_usd, fund_type, source FROM fund WHERE firm_id=? ORDER BY vintage", (fid,)))
    return {"firm": dict(f), "identifiers": refs, "portfolio_by_status": status, "funds": funds}


def firm_investments(db, fid, q):
    limit, offset = _page(q)
    args: list[Any] = [fid]
    extra = ""
    if q.get("status"):
        extra = " AND s.status=?"
        args.append(q["status"])
    rows = _rows(db.execute(
        f"""SELECT c.id AS company_id, c.name, c.domain, c.country, c.funding_total_usd,
                   s.status, s.basis AS status_basis, s.source AS status_source,
                   MIN(i.date) AS first_date, GROUP_CONCAT(DISTINCT i.round_type) AS round_types,
                   GROUP_CONCAT(DISTINCT i.source) AS sources
            FROM investment i JOIN company c ON c.id=i.company_id
            LEFT JOIN company_status s ON s.company_id=c.id
            WHERE i.firm_id=?{extra} GROUP BY c.id ORDER BY first_date LIMIT ? OFFSET ?""",
        (*args, limit, offset)))
    return {"investments": rows, "limit": limit, "offset": offset}


def companies(db, q):
    limit, offset = _page(q)
    if q.get("domain"):
        rows = db.execute("SELECT * FROM company WHERE domain=? LIMIT ? OFFSET ?",
                          (q["domain"].lower(), limit, offset))
    elif q.get("q"):
        rows = db.execute("SELECT * FROM company WHERE name LIKE ? ORDER BY funding_total_usd DESC LIMIT ? OFFSET ?",
                          (f"%{q['q']}%", limit, offset))
    else:
        raise ApiError(400, "give q or domain")
    return {"companies": _rows(rows), "limit": limit, "offset": offset}


def company(db, cid):
    c = db.execute("SELECT * FROM company WHERE id=?", (cid,)).fetchone()
    if not c:
        raise ApiError(404, "no such company")
    return {
        "company": dict(c),
        "status": dict(db.execute("SELECT * FROM company_status WHERE company_id=?", (cid,)).fetchone() or {}),
        "outcomes": _rows(db.execute("SELECT source, status, basis, as_of, date, detail, url FROM outcome WHERE company_id=? ORDER BY as_of", (cid,))),
        "identifiers": _rows(db.execute("SELECT source, key, scheme, value FROM company_ref WHERE company_id=?", (cid,))),
        "investors": _rows(db.execute(
            """SELECT f.id, f.name, f.type, i.source, i.date, i.round_type, i.round_code, i.round_amount_usd
               FROM investment i JOIN firm f ON f.id=i.firm_id WHERE i.company_id=? ORDER BY i.date""", (cid,))),
    }


_index_cache: dict[str, Any] = {}


def index(db, q):
    if not INDEX_PATH.exists():
        raise ApiError(503, "index not built: run python3 -m antivc.export")
    mtime = INDEX_PATH.stat().st_mtime
    if _index_cache.get("mtime") != mtime:
        _index_cache.update(mtime=mtime, doc=json.loads(INDEX_PATH.read_text()))
    doc = _index_cache["doc"]
    mode = {"reported": "r", "broad": "b"}.get(q.get("mode", "reported"))
    if not mode:
        raise ApiError(400, "mode is reported or broad")
    try:
        min_n = int(q.get("min", 25))
        limit = min(MAX_LIMIT, int(q.get("limit", 100)))
    except ValueError:
        raise ApiError(400, "min and limit must be integers")
    t = q.get("type", "venture")
    types = None if t == "all" else VENTURE_TYPES if t == "venture" else set(t.split(","))
    rows = [f for f in doc["firms"] if f["n"] >= min_n and (types is None or f["type"] in types)]
    rows.sort(key=lambda f: -f[mode][2])
    keys = ("died", "expected", "mortality_ratio", "ratio_lo90", "ratio_hi90", "p_worse")
    return {"mode": q.get("mode", "reported"), "built_at": doc["meta"]["built_at"],
            "firms": [{"rank": i + 1, "id": f["id"], "name": f["name"], "type": f["type"],
                       "country": f["country"], "companies": f["n"], **dict(zip(keys, f[mode]))}
                      for i, f in enumerate(rows[:limit])]}


_ROUTES = [
    (re.compile(r"^/v1/sources$"), lambda db, q, m: sources(db, q)),
    (re.compile(r"^/v1/lookup$"), lambda db, q, m: lookup(db, q)),
    (re.compile(r"^/v1/firms$"), lambda db, q, m: firms(db, q)),
    (re.compile(r"^/v1/firms/([\w-]+)$"), lambda db, q, m: firm(db, m.group(1))),
    (re.compile(r"^/v1/firms/([\w-]+)/investments$"), lambda db, q, m: firm_investments(db, m.group(1), q)),
    (re.compile(r"^/v1/companies$"), lambda db, q, m: companies(db, q)),
    (re.compile(r"^/v1/companies/([\w-]+)$"), lambda db, q, m: company(db, m.group(1))),
    (re.compile(r"^/v1/index$"), lambda db, q, m: index(db, q)),
]


def handle(path: str) -> tuple[int, Any]:
    url = urlsplit(path)
    q = {k: v[-1] for k, v in parse_qs(url.query).items()}
    for pattern, fn in _ROUTES:
        m = pattern.match(url.path)
        if m:
            try:
                db = _db()
                try:
                    return 200, fn(db, q, m)
                finally:
                    db.close()
            except ApiError as e:
                return e.status, {"error": str(e)}
    return 404, {"error": "unknown endpoint",
                 "endpoints": [l.split()[1] for l in __doc__.splitlines() if l.startswith("GET ")]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status, body = handle(self.path)
        data = json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args: Any) -> None:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(prog="vcgraph.api")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8710)
    a = ap.parse_args()
    print(f"vcgraph API on http://{a.host}:{a.port}/v1/sources")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
