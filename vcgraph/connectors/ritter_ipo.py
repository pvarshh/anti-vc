"""Jay Ritter's U.S. IPO founding-dates file (IPO-age.xlsx), University of Florida.

Every U.S. IPO since January 1975 (about 16,000; excludes SPACs, unit offers,
small best-efforts deals, ADRs of closed-end funds and the like) with offer
date, issuer name, ticker, CUSIP, the company's founding year, and Ritter's
flag for whether the IPO was venture-backed (1 = VC, 2 = the "growth capital"
subset). This is the standard academic list of U.S. IPOs and the cleanest open
source for the "ipo" outcome with its date.

Every row becomes a company plus an ``ipo`` outcome dated at the offer date.
Names are CRSP-style (upper case, abbreviated, sometimes "LAST FIRST"), so the
resolver mostly links these through ``ids.ticker``. Tickers get reused over the
decades, so a ticker is kept only when it appears once in the file; founding
years of 1900/1901 (Ritter's code for "1901 or earlier") are dropped.

The live file is regenerated whenever new IPOs price, so the download is pinned
to the Internet Archive capture of 9 Oct 2026 (coverage Jan 1975 - Dec 2025).
To move forward, point ``_URL`` at a newer capture and update the sha256.

Terms: free download for research; cite "The IPO Initiative, University of
Florida Warrington College of Business" (Jay R. Ritter).
"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from typing import Iterator

from ..http import download
from ..normalize import name_key
from ..records import RAW_DIR, StagingWriter

SOURCE = "ritter_ipo"
META = {
    "name": "Jay R. Ritter, founding dates of U.S. IPOs 1975-2025 (IPO-age.xlsx)",
    "url": "https://site.warrington.ufl.edu/ritter/ipo-data/",
    "license": "Free for research with citation: The IPO Initiative, University of "
               "Florida Warrington College of Business",
    "as_of": "2025-12-31",
}

_ORIGIN = "https://site.warrington.ufl.edu/ritter/files/IPO-age.xlsx"
_URL = f"https://web.archive.org/web/20261009113119id_/{_ORIGIN}"
_SHA256 = "409919bc5ace44ca42bc38838a80caa3655d0a39375c54cb4f24c1943cb7ce47"
_RAW = RAW_DIR / SOURCE
_FILE = _RAW / "IPO-age-2025-12.xlsx"

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def fetch(refresh: bool = False) -> None:
    download(_URL, _FILE, sha256=_SHA256, refresh=refresh)


def _sheet_rows(path) -> Iterator[dict[str, str | None]]:
    """Rows of the first worksheet as {column letter: text}. Stdlib-only xlsx reader."""
    z = zipfile.ZipFile(path)
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{_NS}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
    root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    for row in root.iter(f"{_NS}row"):
        out: dict[str, str | None] = {}
        for c in row.iter(f"{_NS}c"):
            col = re.match(r"[A-Z]+", c.get("r", "")).group()
            v = c.find(f"{_NS}v")
            t = c.get("t")
            if t == "s" and v is not None:
                out[col] = shared[int(v.text)]
            elif t == "inlineStr":
                out[col] = "".join(x.text or "" for x in c.iter(f"{_NS}t"))
            else:
                out[col] = v.text if v is not None else None
        yield out


def _date(v: str | None) -> str | None:
    v = (v or "").strip()
    if not re.fullmatch(r"(19|20)\d{6}", v):
        return None
    return f"{v[:4]}-{v[4:6]}-{v[6:]}"


def _founded(v: str | None) -> int | None:
    try:
        y = int(float(v or ""))
    except ValueError:
        return None
    return y if 1800 <= y <= 2026 and y not in (1900, 1901) else None


def _ticker(v: str | None) -> str | None:
    t = (v or "").strip().upper()
    return t if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", t) else None


def parse() -> dict[str, int]:
    rows = [r for r in _sheet_rows(_FILE) if _date(r.get("A")) and (r.get("B") or "").strip()]
    tick_n = Counter(_ticker(r.get("C")) for r in rows)
    seen: set[str] = set()
    with StagingWriter(SOURCE) as w:
        for r in rows:
            date, name = _date(r["A"]), r["B"].strip()
            key = f"{date}:{name_key(name) or name}"
            if key in seen:
                continue
            seen.add(key)
            tick = _ticker(r.get("C"))
            ids = {"ticker": tick} if tick and tick_n[tick] == 1 else None
            vc = (r.get("F") or "").strip()
            notes = [{"1": "VC-backed", "2": "growth-capital-backed"}.get(vc, "not VC-backed"
                                                                         if vc == "0" else "")]
            if (r.get("E") or "").strip() == "2":
                notes.append("ADR")
            if (r.get("L") or "").strip() == "1":
                notes.append("rollup")
            if r.get("C"):
                notes.append(f"ticker {r['C'].strip()}")
            if r.get("D"):
                notes.append(f"CUSIP {r['D'].strip()}")
            w.write({
                "kind": "company", "key": key, "name": name,
                "founded": _founded(r.get("K")), "ids": ids,
            })
            w.write({
                "kind": "outcome", "company_key": key, "status": "ipo",
                "as_of": META["as_of"], "date": date, "basis": "reported",
                "detail": "U.S. IPO; " + "; ".join(n for n in notes if n),
                "url": META["url"],
            })
        return w.counts
