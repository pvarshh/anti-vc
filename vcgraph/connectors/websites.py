"""Is the company still there? Our own check of every company website.

For each company domain in the graph this connector looks at the live site,
the way a person would, and records what it finds with the evidence:

  dead      the domain no longer resolves; the domain is parked or for sale;
            only a hosting company's placeholder is left ("Site not found",
            "No such app", "Website expired"); or the site itself announces a
            shutdown (that last one is the company's own report)
  acquired  the site announces it was acquired or is now part of another company
  moved     the site redirects to a different domain (renamed or absorbed)
  alive     a real site answers
  unknown   the site refuses automated visitors, or its robots.txt asks agents
            like this one not to read it

Nothing here comes from a database: it is a measurement, dated, and repeatable.
Run after the connectors that stage company domains (ORDER puts it last).
"""

from __future__ import annotations

import html as _html
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed

from .. import dnscheck
from ..http import read_capped, user_agent
from ..records import RAW_DIR, StagingWriter, read_staging, staged_sources
from ._portfolio import save_json

SOURCE = "websites"
ORDER = 110
META = {
    "name": "Company website check (own measurement)",
    "url": None,
    "license": "Own measurement",
    "as_of": None,
    "description": "Each company's live website, checked for parking, placeholder pages, shutdown and acquisition notices.",
}
_RAW = RAW_DIR / SOURCE
_RESULTS = _RAW / "results.json"
_WORKERS = 128  # more floods the resolver, and live sites fail their name lookups
_TIMEOUT = 12
_MAX_BYTES = 600_000

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE  # an expired certificate doesn't make a site dead

_PARK_HOSTS = set("""
sedoparking.com sedo.com parkingcrew.net bodis.com above.com dan.com afternic.com hugedomains.com
domainmarket.com undeveloped.com buydomains.com brandbucket.com squadhelp.com atom.com uniregistry.com
epik.com efty.com perfectdomain.com domainnamesales.com domainagents.com smartname.com voodoo.com
skenzo.com domainsponsor.com fabulous.com internettraffic.com parklogic.com trafficz.com namebright.com
domainlore.com afternic.net parked.com parkingpage.namecheap.com sav.com spaceship.com
""".split())
_REGISTRARS = set("""
whois.com godaddy.com namecheap.com networksolutions.com register.com gandi.net enom.com tucows.com
name.com hover.com dynadot.com porkbun.com ionos.com 1and1.com ovh.com web.com domain.com
crazydomains.com 123-reg.co.uk hostgator.com bluehost.com namesilo.com squarespace.com
""".split())
_BLOCKED = re.compile(r"^(attention required!? \| cloudflare|just a moment\.*|access denied|403 forbidden|"
                      r"request rejected|ddos-guard|checking your browser|403 \| access blocked|forbidden|"
                      r"you have been blocked|security check|captcha)", re.I)
_CF_GONE = re.compile(r"(dns resolution error|origin dns error|error 1001|error 1016|web server is down|"
                      r"origin is unreachable|host error)\s*\|", re.I)
_HOSTING_HOSTS = {"wix.com", "squarespace.com", "godaddy.com", "shopify.com", "myshopify.com",
                  "webflow.com", "webflow.io", "carrd.co", "weebly.com", "strikingly.com",
                  "hostinger.com", "bluehost.com", "wordpress.com", "framer.com", "notion.so",
                  "linktr.ee", "about.me", "angel.co", "wellfound.com", "linkedin.com",
                  "facebook.com", "instagram.com", "twitter.com", "x.com", "medium.com"}
# phrases only a parked or for-sale domain shows
_PARKED = re.compile(
    r"(this domain (name )?(is|may be) for sale|buy (this|the) domain|domain (name )?(is )?for sale|"
    r"the domain [\w.-]+ is for sale|this domain is parked|parked free|this web ?page (was generated|is parked)|"
    r"this domain has expired|domain (has|is) expired|registered at namecheap|future home of something quite cool|"
    r"hugedomains|sedoparking|domain is pending renewal|reserved domain)", re.I)
# phrases a real site can also use ("Inquire now", "make an offer"): they count
# only on a near-empty page or in the title
_PARKED_WEAK = re.compile(
    r"(inquire (about|now)|make (an|us an|a) offer|related searches|sponsored listings|get this domain|"
    r"own this domain|renew (this|your) domain|afternic|dan\.com|this domain is registered|"
    r"domain (is )?registered (by|to|with)|the owner of this domain|premium domain|parked domain|domain parking|"
    r"is available for (purchase|sale|registration)|(has been |was )?recently registered|ce nom de domaine est|"
    r"diese domain|dominio (est[aá] )?en venta)", re.I)
_PLACEHOLDER = re.compile(
    r"(there isn't a github pages site here|site not found|no such app|herokucdn\.com/error-pages|"
    r"sorry, this shop is currently unavailable|this store does not exist|website expired|"
    r"domain (is )?not (connected|configured)|isn't connected to a (website|site)|"
    r"deployment_not_found|deployment could not be found|account (has been )?suspended|"
    r"this account has been suspended|welcome to nginx|apache2 (ubuntu|debian) default page|"
    r"<title>it works!|index of /|default web site page|web server's default page|"
    r"parked domain name on hostinger|this site (does not exist|is no longer available)|"
    r"project not found|the site you were looking for couldn't be found|unknown domain|web site not found|"
    r"site not configured|hosted by one\.com|webhosting made simple|default (server|parking) page)", re.I)
_SHUTDOWN = re.compile(
    r"\b(we('re| are| have)? (shutting|shut|winding) down|(has|have) (shut|wound) down|"
    r"(is|are) (shutting|winding) down|ceased (operations|trading)|(has|have) ceased (operations|trading)|"
    r"(company|business|we) (is |are )?no longer (operating|in operation|in business)|(is|are) closing (down|our doors|its doors)|"
    r"(has|have) closed (its|our) doors|sunset(ting|ted)? (of )?(our|the|this) (product|service|app|platform)|"
    r"we('ve| have) (made the (difficult|hard) decision|decided) to (close|shut|wind)|"
    r"(is|are) (being )?discontinued|(has|have) been discontinued)\b", re.I)
_ACQUIRED = re.compile(
    r"\b((has|have) been acquired by|(was|were) acquired by|we('ve| have) been acquired|"
    r"(is|are) now (a )?part of|(is|are|has|have) join(ing|ed) forces with|now a part of)\b", re.I)


_robots_cache: dict[str, bool] = {}


def _robots_ok(domain: str) -> bool:
    """robots.txt check with a short timeout (the generic helper waits too long
    for a crawl of every company in the graph)."""
    import urllib.robotparser
    from ._portfolio import _AGENT_TOKENS
    status, _, body = _get(f"https://{domain}/robots.txt", timeout=6)
    if status != 200 or "<html" in body[:500].lower():
        return True
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.splitlines())
    return all(rp.can_fetch(ua, f"https://{domain}/") for ua in (user_agent(), *_AGENT_TOKENS))


def _registrable(host: str | None) -> str:
    from .portfolios import registrable
    return registrable(host) or (host or "")


def _dns(host: str) -> str:
    return dnscheck.status(host)


def _text(page: str) -> tuple[str, str]:
    """(title, first visible text)."""
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    title = _html.unescape(" ".join(m.group(1).split()))[:200] if m else ""
    body = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", page, flags=re.I | re.S)
    body = _html.unescape(re.sub(r"<[^>]+>", " ", body))
    return title, " ".join(body.split())[:4000]


def _get(url: str, timeout: float | None = None) -> tuple[int, str, str]:
    """(status, final URL, body); status 0 when nothing answered."""
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "identity",
                                               "Accept": "text/html,application/xhtml+xml"})
    try:
        with urllib.request.urlopen(req, timeout=timeout or _TIMEOUT, context=_CTX) as r:
            raw = read_capped(r, _MAX_BYTES)
            if raw[:2] == b"\x1f\x8b":  # compressed even though we asked for identity
                import gzip, zlib
                try:
                    raw = gzip.decompress(raw)
                except (OSError, EOFError, zlib.error):
                    raw = zlib.decompressobj(31).decompress(raw)
            body = raw.decode(r.headers.get_content_charset() or "utf-8", "replace")
            return r.status, r.geturl(), body
    except urllib.error.HTTPError as e:
        try:
            body = read_capped(e, _MAX_BYTES).decode("utf-8", "replace")
        except Exception:
            body = ""
        return e.code, e.geturl() or url, body
    except urllib.error.URLError as e:
        # the name didn't resolve here although DNS servers know it: our resolver, not the site
        return (-1 if isinstance(e.reason, socket.gaierror) else 0), url, ""
    except socket.gaierror:
        return -1, url, ""
    except Exception:
        return 0, url, ""


def _quote(text: str, m: re.Match) -> str:
    a, b = max(0, m.start() - 80), min(len(text), m.end() + 120)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def check(domain: str, name: str | None = None) -> dict:
    today = time.strftime("%Y-%m-%d")
    r: dict = {"checked": today}
    bare, www = _dns(domain), _dns("www." + domain)
    if bare == "gone" and www == "gone":
        return {**r, "v": "dead", "why": "dns", "ev": "the domain no longer resolves"}
    if bare == "error" and www == "error":
        return {**r, "v": "unknown", "why": "dnserror", "ev": "DNS servers gave no usable answer"}
    home = f"https://{domain}/" if bare == "ok" else f"https://www.{domain}/"
    if not _robots_ok(domain if bare == "ok" else "www." + domain):
        return {**r, "v": "unknown", "why": "robots"}
    status, final, body = 0, home, ""
    tries = (home, f"http://{domain}/") if bare == "ok" else (home, f"http://www.{domain}/")
    if bare == "ok" and www == "ok":  # many sites answer only on www, the bare name resolving to nothing
        tries += (f"https://www.{domain}/",)
    lookup_failed = False
    for url in tries:
        status, final, body = _get(url)
        if status == -1:
            lookup_failed, status = True, 0
            continue
        if status:
            break
    if not status:
        if lookup_failed:
            return {**r, "v": "unknown", "why": "dnserror", "ev": "our resolver failed to look the name up"}
        return {**r, "v": "unreachable", "why": "no answer", "ev": "nothing answered on http or https"}
    # one hop of meta-refresh or script redirect, common on parked and moved domains
    m = re.search(r"""http-equiv=["']?refresh["']?[^>]*url=([^"'>\s]+)|window\.location(?:\.href)?\s*=\s*["']([^"']+)""",
                  body[:20000], re.I)
    if m and len(body) < 20000:
        target = urllib.parse.urljoin(final, (m.group(1) or m.group(2)).strip())
        if urllib.parse.urlsplit(target).path.rstrip("/") == "/lander":
            return {**r, "v": "dead", "why": "parked", "ev": "redirects to a /lander page, the standard domain-parking landing page"}
        s2, f2, b2 = _get(target)
        if s2:
            status, final, body = s2, f2, b2
    # a page that is only a frame around another site: judge the framed site
    fr = re.search(r"<frame[^>]+src=[\"']?(https?://[^\"'\s>]+)|<iframe[^>]+src=[\"']?(https?://[^\"'\s>]+)[^>]*(100%|100vh)", body[:5000], re.I)
    if fr and len(re.sub(r"<[^>]+>", "", body).strip()) < 200:
        framed = _registrable(urllib.parse.urlsplit(fr.group(1) or fr.group(2)).hostname)
        if framed in _REGISTRARS or framed in _PARK_HOSTS:
            return {**r, "v": "dead", "why": "parked", "ev": f"the domain only frames {framed}"}
        if framed and framed != domain:
            return {**r, "v": "moved", "to": framed, "ev": f"the page frames {framed}"}
    host = _registrable(urllib.parse.urlsplit(final).hostname)
    title, text = _text(body)
    head = f"{title} {text[:2500]}"
    r["final"] = final[:200]
    if host in _PARK_HOSTS or any(host.endswith("." + p) for p in _PARK_HOSTS):
        return {**r, "v": "dead", "why": "parked", "ev": f"redirects to {host}, a domain marketplace"}
    pm = _PARKED.search(head) or _PARKED_WEAK.search(title) or (len(text) < 1500 and _PARKED_WEAK.search(head))
    if pm:
        return {**r, "v": "dead", "why": "parked", "ev": _quote(head, pm)}
    if host != domain and (host in _HOSTING_HOSTS or host in _REGISTRARS):
        return {**r, "v": "dead", "why": "placeholder", "ev": f"redirects to {host}"}
    if _CF_GONE.search(title):
        return {**r, "v": "dead", "why": "placeholder", "ev": f"Cloudflare reports the site's server is gone: {title}"}
    if _BLOCKED.search(title) or (status in (401, 403, 429) and len(text) < 1500):
        return {**r, "v": "unknown", "why": "blocked", "ev": title or f"http {status}"}
    ph = _PLACEHOLDER.search(body[:30000]) if len(text) < 1500 else None
    if ph:
        return {**r, "v": "dead", "why": "placeholder", "ev": _quote(head, _PLACEHOLDER.search(head)) if _PLACEHOLDER.search(head) else ph.group(0)}
    sd = _SHUTDOWN.search(head)
    if sd:
        return {**r, "v": "dead", "why": "shutdown", "ev": _quote(head, sd)}
    ac = _ACQUIRED.search(head)
    if ac:
        return {**r, "v": "acquired", "why": "notice", "ev": _quote(head, ac), "to": host if host != domain else None}
    if host and host != domain:
        return {**r, "v": "moved", "to": host, "ev": f"redirects to {host}"}
    if status >= 500:
        return {**r, "v": "unreachable", "why": f"http {status}", "ev": f"the server answers with error {status}"}
    if status in (404, 410) and len(text) < 400:
        return {**r, "v": "unreachable", "why": f"http {status}", "ev": f"the homepage is gone (error {status})"}
    if not title and len(text) < 30 and "<script" not in body.lower():
        return {**r, "v": "unreachable", "why": "empty", "ev": "the homepage is blank"}
    if name and len(text) > 200 and not _mentions(body, title, text, domain, name):
        return {**r, "v": "repurposed", "ev": f"the site no longer mentions {name}; it now reads: {title or text[:100]}"[:300]}
    return {**r, "v": "alive", "status": status, "title": title[:120]}


def _mentions(body: str, title: str, text: str, domain: str, name: str) -> bool:
    """Does the page still look like this company's? Its name or domain label
    anywhere in the title, text, image alt text or site-name metadata."""
    from ..normalize import name_key
    letters = [c for c in text[:3000] if c.isalpha()]
    if not letters or sum(not c.isascii() for c in letters) > 0.3 * len(letters):
        return True  # mostly non-Latin text: can't judge by spelling
    if text.count("{") > 20 and text.count(";") > 20:
        return True  # what we extracted is styles or script, not the page's words
    hay = name_key(" ".join([title, text, *re.findall(r'(?:alt|content|title)="([^"]{2,80})"', body[:300000])]))
    label = domain.split(".")[0]
    keys = {name_key(name), name_key(label), name_key(re.sub(r"^(get|try|use|join|go|hello|the|my)", "", label))}
    keys |= {name_key(w) for w in re.findall(r"[A-Za-z][A-Za-z0-9]+", name or "")
             if len(w) >= 5 and w.lower() not in _GENERIC_WORDS}
    keys = {k for k in keys if len(k) >= 4 and not k.isdigit()}
    return not keys or any(k in hay for k in keys)


_GENERIC_WORDS = set("""technology technologies network networks capital group labs systems software
solutions global digital media health energy services partners holdings international company
interactive mobile online games studio studios ventures limited corporation""".split())


def _domains() -> dict[str, str | None]:
    """Company domain -> a name for it (portfolio pages and registers first)."""
    out: dict[str, str | None] = {}
    for s in sorted(staged_sources(), key=lambda s: s != "yc"):
        if s in (SOURCE, "dns_liveness"):
            continue
        for rec in read_staging(s, "company"):
            d = rec.get("domain") or (rec.get("ids") or {}).get("domain")
            if d and "." in d:
                d = d.lower()
                if not out.get(d) and rec.get("name") and rec["name"].lower() != d:
                    out[d] = rec["name"]
                out.setdefault(d, None)
    return out


def fetch(refresh: bool = False, max_age: int | None = None, budget: int | None = None) -> None:
    """Check every company domain not yet checked. With max_age (days), also recheck
    up to `budget` older verdicts, oldest first: a rolling refresh that revisits the
    whole set every few weeks without checking it all in one night."""
    _RAW.mkdir(parents=True, exist_ok=True)
    if _dns(f"{uuid.uuid4().hex}.com") != "gone":
        raise RuntimeError("this network's resolver answers for nonexistent domains; "
                           "a liveness check would be meaningless here")
    results = {} if refresh or not _RESULTS.exists() else json.loads(_RESULTS.read_text())
    names = _domains()
    # VCGRAPH_WEB_RECHECK=repurposed,shutdown re-runs those verdicts after a rule change
    again = {x.strip() for x in os.environ.get("VCGRAPH_WEB_RECHECK", "").split(",") if x.strip()}
    todo = sorted(d for d in names if d not in results
                  or results[d].get("v") == "unreachable" and results[d].get("checked") != time.strftime("%Y-%m-%d")
                  or results[d].get("v") in again or results[d].get("why") in again
                  or results[d].get("why") == "dnserror"
                  # deaths judged before DNS was asked directly ("v2") are judged again once
                  or results[d].get("v") == "dead" and results[d].get("why") in ("dns", "unreachable")
                  and not results[d].get("v2"))
    if max_age:
        cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - max_age * 86400))
        stale = sorted((results[d].get("checked") or "", d) for d in names
                       if d in results and (results[d].get("checked") or "") < cutoff)
        have = set(todo)
        todo += [d for _, d in stale[:budget] if d not in have]
    print(f"  checking {len(todo)} company websites ({len(results)} cached)", flush=True)
    lock = threading.Lock()
    done = 0
    with ThreadPoolExecutor(_WORKERS) as pool:
        futs = {pool.submit(_safe_check, d, names.get(d)): d for d in todo}
        for fut in as_completed(futs):
            d = futs[fut]
            with lock:
                prev = results.get(d)
                res = fut.result()
                res["v2"] = True
                if prev and prev.get("v") == "unreachable" and res.get("v") == "unreachable":
                    res.update(_twice(res, f"on {prev['checked']} and {res['checked']}"))  # down on two separate days
                results[d] = res
                done += 1
                if done % 5000 == 0:
                    save_json(_RESULTS, results)
                    print(f"  {done}/{len(todo)}", flush=True)
    save_json(_RESULTS, results)
    # second look, slowly, at every site that didn't answer: a busy crawl drops some
    again = [d for d, r in results.items() if r.get("v") == "unreachable" and r.get("checked") == time.strftime("%Y-%m-%d") and not r.get("second")]
    print(f"  second look at {len(again)} unreachable sites", flush=True)
    global _TIMEOUT
    _TIMEOUT = 25  # slowly: some hosts take 20 seconds to say their server is gone
    with ThreadPoolExecutor(128) as pool:  # different hosts each: only the timeout is slow
        for i, (d, res) in enumerate(zip(again, pool.map(lambda d: _safe_check(d, names.get(d)), again)), 1):
            if res.get("v") == "unreachable":
                res.update(_twice(res, "on two separate attempts"))
            res["second"] = True
            res["v2"] = True
            results[d] = res
            if i % 2000 == 0:
                save_json(_RESULTS, results)
                print(f"  second look {i}/{len(again)}", flush=True)
    save_json(_RESULTS, results)
    # and a slow look at sites whose names our resolver failed under load
    today = time.strftime("%Y-%m-%d")
    slow = [d for d, r in results.items() if r.get("why") == "dnserror" and r.get("checked") == today
            and (r.get("ev") or "").startswith("our resolver")]
    print(f"  slow look at {len(slow)} sites our resolver failed to look up", flush=True)
    _TIMEOUT = 15
    with ThreadPoolExecutor(24) as pool:
        for i, (d, res) in enumerate(zip(slow, pool.map(lambda d: _safe_check(d, names.get(d)), slow)), 1):
            res["v2"] = True
            results[d] = res
            if i % 2000 == 0:
                save_json(_RESULTS, results)
                print(f"  slow look {i}/{len(slow)}", flush=True)
    save_json(_RESULTS, results)
    print(f"  {dict(__import__('collections').Counter(r['v'] for r in results.values()))}", flush=True)


def _twice(res: dict, when: str) -> dict:
    """A site that failed twice. Only no server at all counts as dead: an error page or
    a blank page comes from a server someone still runs, and bot walls send both."""
    if res.get("why") == "no answer":
        return {"v": "dead", "why": "unreachable", "ev": f"{res.get('ev')}, {when}"}
    return {"v": "unknown", "why": "error", "ev": f"{res.get('ev')}, {when}"}


def _safe_check(d: str, name: str | None = None) -> dict:
    try:
        return check(d, name)
    except Exception as e:  # one odd site never stops the run
        return {"checked": time.strftime("%Y-%m-%d"), "v": "unknown", "why": repr(e)[:120]}


def parse() -> dict[str, int]:
    results = json.loads(_RESULTS.read_text()) if _RESULTS.exists() else {}
    with StagingWriter(SOURCE) as w:
        for d, r in sorted(results.items()):
            v = r.get("v")
            if v not in ("dead", "acquired", "moved", "alive", "repurposed"):
                continue
            w.write({"kind": "company", "key": d, "name": d, "domain": d, "ids": {"domain": d}})
            if v == "repurposed":
                continue  # a site that no longer names the company is often a rename or merger: no verdict
            if v == "dead":
                own_words = r.get("why") == "shutdown"
                w.write({"kind": "outcome", "company_key": d,
                         "status": "closed" if own_words else "presumed_closed",
                         "basis": "reported" if own_words else "inferred",
                         "as_of": r["checked"], "detail": f"website check: {r.get('why')}: {r.get('ev', '')}"[:400],
                         "url": f"https://{d}/"})
            elif v == "acquired":
                w.write({"kind": "outcome", "company_key": d, "status": "acquired", "basis": "reported",
                         "as_of": r["checked"], "detail": f"website check: {r.get('ev', '')}"[:400],
                         "url": f"https://{d}/"})
            else:
                w.write({"kind": "outcome", "company_key": d, "status": "operating", "basis": "inferred",
                         "as_of": r["checked"],
                         "detail": f"website check: {'redirects to ' + r['to'] if v == 'moved' else 'site is live'}"})
        return w.counts
