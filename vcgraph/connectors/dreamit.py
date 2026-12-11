"""Dreamit Ventures (Philadelphia / New York), which invests through its
accelerator-style programs (Dreamit Securetech, Healthtech, Urbantech, ...).

About 120 portfolio companies, each with a status (Active, Acquired or
Exited), vertical, fund (Fund I-IV), a website and a short description.
Active becomes "operating"; Acquired and Exited become "acquired" (the raw
label is kept in ``detail``). An acquired company's link often points at its
acquirer (ibm.com, cisco.com, ...), so its domain is kept only when it shares
a token with the company name.

Endpoint: https://dreamit.com/portfolio , a Webflow CMS list paginated 25 per
page as ``?<list-id>_page=N`` (the list id is read from the first page's
"Next Page" link; about a dozen requests). robots.txt only names a sitemap;
dreamit.com publishes no terms of use.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "dreamit"
META = {
    "name": "Dreamit Ventures portfolio",
    "url": "https://dreamit.com/portfolio",
    "license": "No explicit license; public portfolio page (dreamit.com publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_URL = "https://dreamit.com/portfolio"
_RAW = pf.RAW_DIR / SOURCE
_ITEM = "collection-item-3 w-dyn-item"
_MAX_PAGES = 60
FIRM_KEY = "dreamit-ventures"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Dreamit Ventures", "country": "USA",
    "city": "Philadelphia", "website": "https://dreamit.com", "type_hint": "accelerator",
    "ids": {"domain": "dreamit.com"},
}
_STATUS = {"active": "operating", "acquired": "acquired", "exited": "acquired",
           "ipo": "ipo", "public": "ipo", "closed": "closed", "inactive": "closed"}


def _save(path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def _next_page(page: str) -> tuple[str, int] | None:
    """(list id, page number) of the portfolio list's "Next Page" link, if any."""
    first = page.find(_ITEM)
    for m in re.finditer(r'href="\?(\w+)_page=(\d+)"[^>]*aria-label="Next Page"', page):
        if first != -1 and m.start() > first:
            return m.group(1), int(m.group(2))
    return None


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    for old in _RAW.glob("page_*.html"):
        old.unlink()
    url, n = _URL, 1
    while n <= _MAX_PAGES:
        body = pf.get(url)
        page = body.decode("utf-8", "replace")
        if _ITEM not in page:
            if n == 1:
                raise RuntimeError("Dreamit portfolio page has no items; layout changed?")
            break
        _save(_RAW / f"page_{n:02d}.html", body)
        nxt = _next_page(page)
        if not nxt or nxt[1] <= n:
            break
        n = nxt[1]
        url = f"{_URL}?{nxt[0]}_page={n}"
    pf.mark_fetched(SOURCE, endpoint=_URL)


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def _field(item: str, name: str) -> str:
    m = re.search(rf'fs-cmsfilter-field="{name}"[^>]*>(.*?)</div>', item, re.S)
    return _text(m.group(1)) if m else ""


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


def parse() -> dict[str, int]:
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for path in sorted(_RAW.glob("page_*.html")):
            page = path.read_text(encoding="utf-8", errors="replace")
            for item in page.split(f'class="{_ITEM}"')[1:]:
                link = re.search(r'<a [^>]*href="([^"]*)"[^>]*class="portfolio-website-link"[^>]*>(.*?)</a>',
                                 item, re.S)
                alt = re.search(r'<img [^>]*alt="([^"]*)"', item)
                name = _text(alt.group(1)) if alt else ""
                if not name and link:
                    name = re.sub(r"^Visit\s+", "", _text(link.group(2)))
                key = _slug(name)
                if not name or not key or key in seen:
                    continue
                seen.add(key)
                website = html.unescape(link.group(1)) if link else None
                dom = domain(website) if website and website.startswith("http") else None
                label = _field(item, "Status")
                status = _STATUS.get(label.lower())
                if status == "acquired" and not _own_domain(name, dom):
                    dom = None  # the link points at the acquirer, not the company
                w.write({
                    "kind": "company", "key": key, "name": name, "domain": dom,
                    "category": _field(item, "Vertical") or None,
                    "ids": {"domain": dom} if dom else None,
                })
                w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": key,
                         "round_type": "accelerator"})
                if status:
                    w.write({
                        "kind": "outcome", "company_key": key, "status": status,
                        "as_of": as_of, "basis": "reported", "detail": label,
                    })
        return w.counts
