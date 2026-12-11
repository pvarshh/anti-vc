"""Download helper shared by connectors: caching, a generic User-Agent, retries."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Generic client name, sent everywhere. SEC EDGAR requires automated clients to
# declare a name and contact address: VCGRAPH_USER_AGENT carries one, and it is
# sent to SEC hosts only, never to the firm and company sites or the archives.
DEFAULT_UA = "vcgraph/0.1 (open research dataset builder)"
DECLARE_TO = ("sec.gov",)
MAX_WAIT = 60.0  # longest Retry-After honoured; past it the request fails instead


def user_agent(url: str | None = None) -> str:
    declared = os.environ.get("VCGRAPH_USER_AGENT")
    if declared and url:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in DECLARE_TO):
            return declared
    return DEFAULT_UA


def read_capped(resp, limit: int, seconds: float = 30.0) -> bytes:
    """Read up to `limit` bytes, giving up after `seconds` in all: a server that
    trickles a byte at a time defeats a per-read timeout."""
    end = time.monotonic() + seconds
    chunks, got = [], 0
    while got < limit:
        if time.monotonic() > end:
            raise TimeoutError(f"read took over {seconds:.0f}s")
        b = resp.read(min(65536, limit - got))
        if not b:
            break
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)


def download(url: str, dest: Path, *, sha256: str | None = None,
             headers: dict[str, str] | None = None, retries: int = 4,
             refresh: bool = False) -> Path:
    """Fetch ``url`` to ``dest`` unless it is already there. Verify sha256 if given."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not refresh:
        if sha256 is None or _sha256(dest) == sha256:
            return dest
    body = request(url, headers=headers, retries=retries)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(body)
    if sha256 is not None and _sha256(tmp) != sha256:
        tmp.unlink()
        raise RuntimeError(f"checksum mismatch for {url}")
    tmp.replace(dest)
    return dest


def request(url: str, *, data: bytes | None = None,
            headers: dict[str, str] | None = None, retries: int = 4,
            timeout: float = 120) -> bytes:
    h = {"User-Agent": user_agent(url), **(headers or {})}
    delay = 2.0
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return read_capped(r, 1 << 34, max(timeout * 5, 300))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == retries:
                raise
            retry_after = e.headers.get("Retry-After")
            wait = float(retry_after) if retry_after and retry_after.isdigit() else delay
            if wait > MAX_WAIT:
                raise  # a server asking for hours (seen: robots.txt) would stall a whole run
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
            time.sleep(delay)
        delay *= 2
    raise AssertionError("unreachable")


def get_json(url: str, params: dict[str, Any] | None = None, **kw: Any) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    return json.loads(request(url, **kw))


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
