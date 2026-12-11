"""Amplify.LA (Amplify), a Los Angeles seed investor that began as an accelerator.

About 90 portfolio companies, each tagged on the portfolio page with a
WordPress "portfolio-status" term, Active or Exited, plus sector tags and the
company's website. Active becomes an "operating" outcome and Exited an
"acquired" one (the site does not say whether an exit was a sale or an IPO);
untagged companies get no outcome. An exited company's link may point
at its acquirer, so its domain is kept only when it shares a token with the
company name.

Endpoints (WordPress; the portfolio post type is not exposed in wp-json):
* https://amplify.la/portfolio/ : one HTML page with an ``<article
  id="post-N" class="... portfolio-status-<s> portfolio-tags-<t>">`` per
  company (status, sector tags, website link, logo).
* https://amplify.la/?post_type=portfolio&feed=rss2&paged=N : the RSS feed of
  the same post type, 10 per page, giving each post's title (company name) and
  permalink; joined on the post id in its guid.

robots.txt allows everything but asks for ``Crawl-delay: 10``, which fetch()
honours (about ten requests in all). The site publishes a privacy policy but
no terms of use.
"""

from __future__ import annotations

import html
import re

from ..normalize import domain
from ..records import StagingWriter
from . import _portfolio as pf

SOURCE = "amplify"
META = {
    "name": "Amplify.LA portfolio",
    "url": "https://amplify.la/portfolio/",
    "license": "No explicit license; public portfolio page (amplify.la publishes no terms of use)",
    "as_of": pf.fetched_or_live(SOURCE),
}

_PAGE = "https://amplify.la/portfolio/"
_FEED = "https://amplify.la/?post_type=portfolio&feed=rss2&paged={}"
_RAW = pf.RAW_DIR / SOURCE
_PAUSE = 10.0  # robots.txt Crawl-delay
_MAX_FEED_PAGES = 40
FIRM_KEY = "amplify-la"
_FIRM = {
    "kind": "firm", "key": FIRM_KEY, "name": "Amplify.LA", "country": "USA",
    "city": "Los Angeles", "website": "https://amplify.la", "type_hint": "vc",
    "ids": {"domain": "amplify.la"},
}
_STATUS = {"active": ("operating", "Active"), "exited": ("acquired", "Exited")}


def _save(path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def fetch(refresh: bool = False) -> None:
    if (_RAW / "_fetched.json").exists() and not refresh:
        return
    body = pf.get(_PAGE, pause=_PAUSE)
    if b"type-portfolio" not in body:
        raise RuntimeError("Amplify portfolio page has no portfolio posts; layout changed?")
    _save(_RAW / "portfolio.html", body)
    for old in _RAW.glob("feed_*.xml"):
        old.unlink()
    for n in range(1, _MAX_FEED_PAGES + 1):
        try:
            feed = pf.get(_FEED.format(n), pause=_PAUSE)
        except Exception as e:  # WordPress answers 404 past the last page
            if getattr(e, "code", None) == 404:
                break
            raise
        if b"<item>" not in feed:
            break
        _save(_RAW / f"feed_{n:02d}.xml", feed)
    pf.mark_fetched(SOURCE, endpoint=_PAGE, feed=_FEED.format("N"))


def _text(fragment: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def _feed_posts() -> dict[str, tuple[str, str]]:
    """post id -> (title, permalink) from the cached RSS pages."""
    posts: dict[str, tuple[str, str]] = {}
    for path in sorted(_RAW.glob("feed_*.xml")):
        xml = path.read_text(encoding="utf-8", errors="replace")
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
            guid = re.search(r"<guid[^>]*>[^<]*?[?&;]p=(\d+)\s*</guid>", item)
            title = re.search(r"<title>(.*?)</title>", item, re.S)
            link = re.search(r"<link>(.*?)</link>", item, re.S)
            if guid and title:
                posts[guid.group(1)] = (_text(title.group(1)), (link.group(1).strip() if link else ""))
    return posts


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


def _name_from_alt(alt: str) -> str:
    """Fallback name from the logo's alt text ('Acquired Clutter logo' -> 'Clutter')."""
    s = re.sub(r"(?i)\b(acquired|logo|header-logo|square|\d+)\b", " ", alt)
    return " ".join(s.split())


def parse() -> dict[str, int]:
    page = (_RAW / "portfolio.html").read_text(encoding="utf-8", errors="replace")
    posts = _feed_posts()
    as_of = pf.fetched_on(SOURCE)
    with StagingWriter(SOURCE) as w:
        w.write(_FIRM)
        seen: set[str] = set()
        for chunk in re.split(r'(?=<article id="post-\d+")', page)[1:]:
            m = re.match(r'<article id="post-(\d+)" class="([^"]*)"', chunk)
            if not m or "type-portfolio" not in m.group(2):
                continue
            pid, classes = m.group(1), m.group(2).split()
            if pid in seen:
                continue
            seen.add(pid)
            chunk = chunk[: chunk.find("</article>")] if "</article>" in chunk else chunk
            title, permalink = posts.get(pid, ("", ""))
            name = title
            if not name:
                alt = re.search(r'<img[^>]*\balt="([^"]*)"', chunk)
                name = _name_from_alt(html.unescape(alt.group(1))) if alt else ""
            if not name:
                slug = permalink.rstrip("/").rsplit("/", 1)[-1] if permalink else ""
                name = slug.replace("-", " ").title()
            if not name:
                continue
            website = None
            for href in re.findall(r'<a [^>]*href="([^"]+)"', chunk):
                href = html.unescape(href)
                if "amplify.la" not in href:
                    website = href
                    break
            dom = domain(website)
            if "portfolio-status-exited" in classes and not _own_domain(name, dom):
                dom = None  # an exited company's link may point at its acquirer
            tags = [c[len("portfolio-tags-"):] for c in classes if c.startswith("portfolio-tags-")]
            category = ", ".join(t.replace("-", " ").title() for t in tags if t != "active") or None
            w.write({
                "kind": "company", "key": pid, "name": name, "domain": dom,
                "category": category, "ids": {"domain": dom} if dom else None,
            })
            w.write({"kind": "investment", "firm_key": FIRM_KEY, "company_key": pid,
                     "round_type": "unknown"})
            for c in classes:
                if c.startswith("portfolio-status-") and c[len("portfolio-status-"):] in _STATUS:
                    status, label = _STATUS[c[len("portfolio-status-"):]]
                    w.write({
                        "kind": "outcome", "company_key": pid, "status": status,
                        "as_of": as_of, "basis": "reported", "detail": label,
                        "url": permalink or None,
                    })
                    break
        return w.counts
