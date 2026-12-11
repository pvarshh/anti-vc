"""Index Ventures portfolio, from https://www.indexventures.com/companies/.

The site is server-rendered HTML (Wagtail; not Gatsby, so there is no
page-data JSON). The companies page lists every company (~335) as
``<li data-backed data-regions data-sectors>`` with a slug, a name and, for
some, a "ticker" line: an exchange ticker ("NASDAQ: DDOG", "LON: ROO"), or
free text such as an acquirer's name ("Netlify") or a former name ("f.k.a.
illicopro"). ``data-backed`` marks companies Index backed at Seed. Company
pages (``/companies/<slug>/``) add the website; one request each (~335),
cached trimmed to the ``<article>`` element in ``details.json``.

Status mapping (stated by Index, as of the fetch date): an exchange ticker ->
ipo. Nothing else: a bare company name in the ticker line is not labelled as
an acquisition (the same line also holds former names), and Index does not
label any company as current or closed. No dates.

Terms: https://www.indexventures.com/disclaimer/ ("Disclaimers & Disclosures")
says nothing about automated access; it asks that site content not be
reproduced without consent. robots.txt only disallows PDFs and landing pages.
"""

from __future__ import annotations

import html
import http.client
import re
import time
import urllib.error

from ..normalize import domain
from ..records import RAW_DIR, StagingWriter
from . import _portfolio as P

SOURCE = "indexventures"
BASE = "https://www.indexventures.com"
URL = BASE + "/companies/"
TERMS = BASE + "/disclaimer/"
META = {
    "name": "Index Ventures portfolio",
    "url": URL,
    "license": f"No explicit license; public portfolio page (see {TERMS})",
    "as_of": P.fetched_or_live(SOURCE),
}

FIRM_KEY = "indexventures"
_RAW = RAW_DIR / SOURCE

_ITEM = re.compile(r'<li\s+class="[^"]*\bjs-company\b[^"]*"(?P<attrs>.*?)>\s*'
                   r'<a href="/companies/(?P<slug>[^"/]+)/"[^>]*>(?P<body>.*?)</a>', re.S)
_TICKER = re.compile(r"^[A-Z]{2,8}\s*:\s*\S+$")


def _attr(attrs: str, name: str) -> list[str]:
    m = re.search(name + r"""=(['"])(.*?)\1""", attrs, re.S)
    if not m:
        return []
    return re.findall(r'"([^"]*)"', html.unescape(m.group(2)))


def _companies(page: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for m in _ITEM.finditer(page):
        slug = m.group("slug")
        body = m.group("body")
        t = re.search(r'<span class="ticker-symbol">(.*?)</span>', body, re.S)
        name = re.sub(r"<span.*", "", body, flags=re.S)
        out.setdefault(slug, {
            "name": html.unescape(re.sub(r"<[^>]+>", " ", name)).strip(),
            "ticker": " ".join(html.unescape(t.group(1)).split()) if t else None,
            "backed": _attr(m.group("attrs"), "data-backed"),
            "sectors": _attr(m.group("attrs"), "data-sectors"),
        })
    return out


def _sector_labels(page: str) -> dict[str, str]:
    m = re.search(r'<select[^>]*name="sector"[^>]*>(.*?)</select>', page, re.S)
    if not m:
        return {}
    return {v: html.unescape(lab).strip()
            for v, lab in re.findall(r'<option value="([^"]+)"[^>]*>([^<]*)</option>', m.group(1))
            if v != "all"}


def _trim(page: str) -> str:
    """Keep the company page's <article> (header, facts, website link)."""
    m = re.search(r"<article\b.*?</article>", page, re.S | re.I)
    h = m.group(0) if m else page
    h = re.sub(r"<(script|style|svg|noscript|template)\b.*?</\1>", "", h, flags=re.S | re.I)
    h = re.sub(r"<(link|meta|img|source|path|input)\b[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    h = re.sub(r'\s(class|style|srcset|sizes|data-[\w-]+)="[^"]*"', "", h)
    return re.sub(r"\s+", " ", h).strip()


# Errors worth retrying later (vcgraph.http retries only URLError/timeouts).
_TRANSIENT = (ConnectionError, TimeoutError, http.client.HTTPException, urllib.error.URLError)


def _get_page(url: str) -> bytes:
    """P.get with two extra tries for dropped connections."""
    for attempt in range(3):
        try:
            return P.get(url)
        except urllib.error.HTTPError:
            raise
        except _TRANSIENT:
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def fetch(refresh: bool = False) -> None:
    raw = P.raw_dir(SOURCE)
    path = raw / "companies.html"
    if not refresh and path.exists() and (raw / "_fetched.json").exists():
        return
    body = P.get(URL)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    comps = _companies(body.decode("utf-8", "replace"))
    if not comps:
        raise RuntimeError(f"{SOURCE}: no companies found in {URL}; page layout changed?")

    details_path = raw / "details.json"
    details: dict[str, str | None] = {}
    if details_path.exists() and not refresh:
        details = P.load_json(details_path)
    todo = [s for s in sorted(comps) if s not in details]
    failed: list[str] = []
    try:
        for i, slug in enumerate(todo, 1):
            try:
                details[slug] = _trim(_get_page(f"{URL}{slug}/").decode("utf-8", "replace"))
            except urllib.error.HTTPError as e:
                if e.code not in (404, 410):
                    failed.append(f"{slug}: HTTP {e.code}")
                    continue
                details[slug] = None
            except _TRANSIENT as e:
                failed.append(f"{slug}: {e!r}")
                continue
            if i % 25 == 0:
                P.save_json(details_path, details)
    finally:
        P.save_json(details_path, details)
    if failed:
        raise RuntimeError(f"{SOURCE}: {len(failed)} company pages failed (e.g. {failed[0]}); "
                           "run fetch again to resume")
    P.mark_fetched(SOURCE, endpoint=URL, detail_pages=URL + "<slug>/",
                   companies=len(comps), details=len(details))


def _website(h: str | None) -> str | None:
    if not h:
        return None
    m = re.search(r"<li>\s*Website\s*</li>\s*<li>\s*<a[^>]*href=\"([^\"]+)\"", h)
    return html.unescape(m.group(1)) if m else None


def parse() -> dict[str, int]:
    as_of = P.fetched_on(SOURCE)
    page = (_RAW / "companies.html").read_text(encoding="utf-8")
    comps = _companies(page)
    labels = _sector_labels(page)
    details_path = _RAW / "details.json"
    details = P.load_json(details_path) if details_path.exists() else {}
    with StagingWriter(SOURCE) as w:
        w.write({"kind": "firm", "key": FIRM_KEY, "name": "Index Ventures",
                 "website": "https://www.indexventures.com", "type_hint": "vc",
                 "ids": {"domain": "indexventures.com"}})
        for slug, c in comps.items():
            dom = domain(_website(details.get(slug)))
            cats = [labels.get(s, s) for s in c["sectors"]]
            w.write({"kind": "company", "key": slug, "name": c["name"] or slug,
                     "domain": dom, "category": "|".join(cats) or None,
                     "ids": {"domain": dom} if dom else None})
            seed = any(b in ("seed", "all-seed") for b in c["backed"])
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": slug,
                     "round_type": "seed" if seed else "unknown"})
            ticker = c["ticker"]
            if ticker and _TICKER.match(ticker):
                w.write({"kind": "outcome", "company_key": slug, "status": "ipo",
                         "as_of": as_of, "basis": "reported", "detail": ticker,
                         "url": f"{URL}{slug}/"})
        return w.counts
