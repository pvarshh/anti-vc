"""Entrepreneurs First (EF) portfolio directory.

Source: the public portfolio page https://www.joinef.com/portfolio/
(WordPress, custom post type ``company``). The WordPress REST API is closed
(``/wp-json/wp/v2/*`` answers 401, "restricted by Kadence Security"), so this
connector replays the page's own jQuery calls to ``/wp-admin/admin-ajax.php``:

* ``action=loadmore``   the "load more" pages of company tiles (24 per page)
* ``action=filter``     the portfolio filtered on the ``stage`` taxonomy
  (value ``exit``); ``filter_featured`` for the featured tiles
* ``action=getcompany`` one company's detail overlay (website, location,
  sectors), fetched only for exits, featured companies and any company the
  paging missed, to stay near 100 requests at the 10 s crawl delay; other
  companies have no website/domain

plus ``/company-sitemap.xml`` (Yoast) as the complete list of company slugs.
A tile gives name, one-liner, founded year and, when set, the EF location
(programme site) and sectors. EF companies are formed inside the programme,
so the founded year doubles as the cohort year (used as the investment date).

Status: EF's ``stage`` taxonomy has an "Exit" value (other values are funding
stages). Exit -> acquired (EF does not distinguish acquisitions from IPOs).
Nothing marks closed companies, so only exits produce outcomes.

Terms: robots.txt allows everything and asks ``Crawl-delay: 10``, which is
honoured (10 s between requests). The site's only legal page, the Regulatory
Disclaimer (https://www.joinef.com/disclaimer), is silent on automated access
but says "Hyperlinks to this website or the inclusion or presentation of
information on other websites are only permitted with the prior explicit
consent of EFIM".
"""

from __future__ import annotations

import html
import json
import re
import shutil
import urllib.error
import urllib.parse
from typing import Any

from ..normalize import domain
from ..records import StagingWriter
from ._portfolio import fetched_on, fetched_or_live, get, mark_fetched, raw_dir

SOURCE = "ef"
META = {
    "name": "Entrepreneurs First portfolio",
    "url": "https://www.joinef.com/portfolio/",
    "license": ("No explicit license; public portfolio page. EF's Regulatory Disclaimer "
                "(https://www.joinef.com/disclaimer) requires prior consent to present its "
                "information on other websites"),
    "as_of": fetched_or_live(SOURCE),
}

_BASE = "https://www.joinef.com"
_PAGE = _BASE + "/portfolio/"
_SITEMAP = _BASE + "/company-sitemap.xml"
_AJAX = _BASE + "/wp-admin/admin-ajax.php"
_PAUSE = 10.0  # robots.txt Crawl-delay
_MAX_DETAILS = 200
_FIRM_KEY = "ef"

# EF location taxonomy slug -> (city, ISO3). "europe", "external", "other": unknown.
_LOCATIONS = {
    "london": ("London", "GBR"), "berlin": ("Berlin", "DEU"), "paris": ("Paris", "FRA"),
    "singapore": ("Singapore", "SGP"), "bangalore": ("Bangalore", "IND"),
    "toronto": ("Toronto", "CAN"), "hong-kong": ("Hong Kong", "HKG"),
    "new-york": ("New York", "USA"), "san-francisco": ("San Francisco", "USA"),
}


# --- fetch -------------------------------------------------------------------

def _flat(prefix: str, v: Any, out: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Serialize like jQuery.param: a[b][0][c]=x, a[d][]=y."""
    if isinstance(v, dict):
        for k, x in v.items():
            _flat(f"{prefix}[{k}]" if prefix else k, x, out)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _flat(f"{prefix}[{i}]" if isinstance(x, (dict, list)) else f"{prefix}[]", x, out)
    else:
        out.append((prefix, "" if v is None else str(v)))
    return out


def _ajax(data: dict[str, Any]) -> bytes:
    body = urllib.parse.urlencode(_flat("", data, [])).encode()
    return get(_AJAX, data=body, pause=_PAUSE, headers={
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
    })


def _page_vars(page: str) -> tuple[dict, dict]:
    pv = json.loads(re.search(r"var php_variables = (\{.*?\});\s*\n", page).group(1))
    fs = json.loads(re.search(r"var filter_settings = (\{.*?\});\s*\n", page).group(1))
    return pv, fs


def _write(path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def _cached(path, make) -> bytes:
    if path.exists():
        return path.read_bytes()
    body = make()
    _write(path, body)
    return body


def fetch(refresh: bool = False) -> None:
    raw = raw_dir(SOURCE)
    if (raw / "_fetched.json").exists() and not refresh:
        return
    if refresh:
        for sub in ("list", "exit", "company"):
            shutil.rmtree(raw / sub, ignore_errors=True)
        for f in ("portfolio.html", "company-sitemap.xml", "_fetched.json"):
            (raw / f).unlink(missing_ok=True)
    # Partial downloads from an interrupted run are reused (fetch resumes).
    page = _cached(raw / "portfolio.html", lambda: get(_PAGE, pause=_PAUSE)).decode("utf-8")
    _cached(raw / "company-sitemap.xml", lambda: get(_SITEMAP, pause=_PAUSE))
    pv, fs = _page_vars(page)

    # every company tile, page by page (page 1 is in portfolio.html)
    for p in range(1, int(pv["max_page"])):
        _cached(raw / "list" / f"page_{p + 1:03d}.html", lambda p=p: _ajax(
            {"action": "loadmore", "query": pv["posts"], "page": p, "format": "default"}))

    # exits: filtered list, its further pages, and the featured exits
    def filtered(path, filt):
        res = json.loads(_cached(path, lambda: _ajax({
            "action": "filter", "query": pv["posts"], "page": pv["current_page"],
            "filter_settings": fs, "filter_data": filt, "format": "default"})))
        for p in range(1, int(res.get("max_page") or 1)):
            _cached(path.with_name(f"{path.stem}_page_{p + 1:03d}.html"), lambda p=p: _ajax(
                {"action": "loadmore", "query": res["posts"], "page": p, "format": "default"}))
        return res

    res = filtered(raw / "exit" / "exit.json", {"stage": ["exit"]})
    _cached(raw / "exit" / "featured.json", lambda: _ajax({
        "action": "filter_featured", "query": pv["featured_posts"],
        "page": pv["current_page"], "filter_settings": fs,
        "filter_data": {"stage": ["exit"]}, "format": "default"}))
    exits = _exit_slugs(raw)
    if len(exits) < int(res.get("found_posts") or 0):
        # paging dropped some: re-query in smaller slices that fit one page
        for year in re.findall(r'name="founded" value="(\d{4})"', page):
            filtered(raw / "exit" / f"exit_{year}.json", {"stage": ["exit"], "founded": [year]})
        exits = _exit_slugs(raw)

    # detail overlays: exits, featured companies, and slugs the paging missed
    tiles = _tiles(raw)
    want = list(dict.fromkeys(
        [s for s in exits]
        + [s for s, t in tiles.items() if t["featured"]]
        + [s for s in _sitemap(raw) if s not in tiles]))
    failures = 0
    for slug in want[:_MAX_DETAILS]:
        path = raw / "company" / f"{slug}.html"
        try:
            _cached(path, lambda slug=slug: _ajax({
                "action": "getcompany", "company": slug, "index": 0, "featured": ""}))
            failures = 0
        except (urllib.error.URLError, OSError) as e:  # HTTPError, resets, timeouts
            failures += 1
            if failures >= 3:  # the site is pushing back: stop; a rerun resumes here
                raise RuntimeError(f"ef: {failures} failed detail requests in a row") from e
    mark_fetched(SOURCE, endpoint=_AJAX, page=_PAGE, sitemap=_SITEMAP)


# --- parse helpers -------------------------------------------------------------

_TILE_SPLIT = re.compile(r'<div class="tile tile--company')
_TAG = re.compile(r"<a class='(locationtag|categorytag)' href='[^']*/(?:location|industry)/([^/']+)/?'>([^<]*)</a>")


def _text(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _meta(block: str, label: str) -> str | None:
    m = re.search(r'meta__row__name[^>]*>\s*' + label + r'\s*</div>.*?'
                  r'class="meta__row__(?:name|value)[^"]*">(.*?)</div>', block, re.S)
    return _text(m.group(1)) if m else None


def _parse_tiles(fragment: str, out: dict[str, dict]) -> None:
    for chunk in _TILE_SPLIT.split(fragment)[1:]:
        m = re.search(r'data-companyname="([^"]*)"[^>]*data-companyslug="([^"]+)"', chunk)
        if not m:
            m2 = re.search(r'data-companyslug="([^"]+)"', chunk)
            n2 = re.search(r'data-companyname="([^"]*)"', chunk)
            if not (m2 and n2):
                continue
            name, slug = n2.group(1), m2.group(1)
        else:
            name, slug = m.group(1), m.group(2)
        cur = out.setdefault(slug, {"name": html.unescape(name).strip(), "featured": False,
                                    "locations": [], "sectors": [], "founded": None})
        cur["featured"] |= 'data-featured="true"' in chunk[:400]
        for kind, tslug, label in _TAG.findall(chunk):
            lst = cur["locations"] if kind == "locationtag" else cur["sectors"]
            val = tslug if kind == "locationtag" else html.unescape(label).strip()
            if val not in lst:
                lst.append(val)
        f = _meta(chunk, "Founded")
        if f and f.isdigit():
            cur["founded"] = int(f)


def _fragments(raw) -> list[str]:
    frags = [(raw / "portfolio.html").read_text(encoding="utf-8")]
    frags += [p.read_text(encoding="utf-8") for p in sorted((raw / "list").glob("*.html"))]
    return frags


def _tiles(raw) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for frag in _fragments(raw):
        _parse_tiles(frag, out)
    return out


def _exit_slugs(raw) -> list[str]:
    out: dict[str, dict] = {}
    for p in sorted((raw / "exit").glob("*")):
        body = p.read_text(encoding="utf-8")
        if p.suffix == ".json":
            body = json.loads(body).get("content") or ""
        _parse_tiles(body, out)
    return list(out)


def _sitemap(raw) -> list[str]:
    xml = (raw / "company-sitemap.xml").read_text(encoding="utf-8")
    return re.findall(r"<loc>https://www\.joinef\.com/companies/([^/<]+)/?</loc>", xml)


def _detail(raw, slug: str) -> dict[str, Any] | None:
    p = raw / "company" / f"{slug}.html"
    if not p.exists():
        return None
    s = p.read_text(encoding="utf-8")
    name = re.search(r'class="company__name[^"]*">(.*?)</h3>', s, re.S)
    site = re.search(r'meta__row__name[^>]*>\s*Website\s*</div>.*?<a href="([^"]+)"', s, re.S)
    founded = _meta(s, "Founded")
    tags = _TAG.findall(s)
    return {
        "name": _text(name.group(1)) if name else None,
        "website": html.unescape(site.group(1)) if site else None,
        "founded": int(founded) if founded and founded.isdigit() else None,
        "locations": [t for k, t, _ in tags if k == "locationtag"],
        "sectors": [html.unescape(lbl).strip() for k, _, lbl in tags if k == "categorytag"],
    }


def parse() -> dict[str, int]:
    raw = raw_dir(SOURCE)
    as_of = fetched_on(SOURCE)
    tiles = _tiles(raw)
    exits = set(_exit_slugs(raw))
    slugs = list(dict.fromkeys(list(tiles) + _sitemap(raw)))
    with StagingWriter(SOURCE) as w:
        w.write({
            "kind": "firm", "key": _FIRM_KEY, "name": "Entrepreneurs First",
            "website": "https://www.joinef.com", "type_hint": "accelerator",
            "country": "GBR", "city": "London", "ids": {"domain": "joinef.com"},
        })
        for slug in slugs:
            t = tiles.get(slug) or {}
            d = _detail(raw, slug) or {}
            name = d.get("name") or t.get("name")
            if not name:
                continue  # in the sitemap only, details not fetched
            locs = d.get("locations") or t.get("locations") or []
            city, iso = next((_LOCATIONS[x] for x in locs if x in _LOCATIONS), (None, None))
            founded = d.get("founded") or t.get("founded")
            founded = founded if founded and 1990 <= founded <= 2100 else None
            dom = domain(d.get("website"))
            sectors = d.get("sectors") or t.get("sectors") or []
            w.write({
                "kind": "company", "key": slug, "name": name, "domain": dom,
                "country": iso, "city": city, "category": "|".join(sectors) or None,
                "founded": founded, "ids": {"domain": dom} if dom else None,
            })
            w.write({
                "kind": "investment", "firm_key": _FIRM_KEY, "company_key": slug,
                "date": str(founded) if founded else None, "round_type": "accelerator",
            })
            if slug in exits:
                w.write({
                    "kind": "outcome", "company_key": slug, "status": "acquired",
                    "as_of": as_of, "basis": "reported", "detail": "Exit",
                    "url": f"{_BASE}/companies/{slug}/",
                })
        return w.counts
