"""Does a domain exist? Asked of DNS servers directly, so the answer is the real one.

The operating system's resolver is no good for this at scale: flooded with lookups,
macOS (and resolvers such as Tailscale's) answer "no such name" for domains that
exist, and a crawl then records live companies as dead. Here a domain is "gone"
only on an explicit NXDOMAIN, or on an answer with no address at all, from the
configured resolver and again from a second one. Timeouts and server failures are
"error": unknown, to be asked again later, never evidence of death.
"""

from __future__ import annotations

import random
import socket
import struct
import threading
from functools import lru_cache

SECOND_OPINION = "1.1.1.1"
_GATE = threading.BoundedSemaphore(48)  # a flooded resolver drops queries
_A, _AAAA = 1, 28


@lru_cache(maxsize=1)
def nameservers() -> tuple[str, ...]:
    out = []
    try:
        for line in open("/etc/resolv.conf"):
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver" and "." in parts[1]:
                out.append(parts[1])
    except OSError:
        pass
    if SECOND_OPINION not in out:
        out.append(SECOND_OPINION)
    return tuple(out)


def _packet(name: str, qtype: int) -> tuple[int, bytes]:
    labels = name.rstrip(".").encode("idna").split(b".")
    if any(not 0 < len(x) < 64 for x in labels):
        raise UnicodeError("bad label")
    tid = random.getrandbits(16)
    q = b"".join(bytes([len(x)]) + x for x in labels) + b"\0"
    return tid, struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0) + q + struct.pack(">HH", qtype, 1)


def ask(name: str, qtype: int, server: str, timeout: float = 2.5, tries: int = 3) -> tuple[int, int] | None:
    """(rcode, answer count) from one server, or None when it never gave a usable answer."""
    tid, pkt = _packet(name, qtype)
    with _GATE:
        return _ask(tid, pkt, server, timeout, tries)


def _ask(tid: int, pkt: bytes, server: str, timeout: float, tries: int) -> tuple[int, int] | None:
    for _ in range(tries):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(timeout)
                s.connect((server, 53))
                s.send(pkt)
                while True:
                    data = s.recv(4096)
                    if len(data) >= 12 and struct.unpack(">H", data[:2])[0] == tid:
                        break
        except OSError:
            continue
        try:
            rcode, addrs = parse(data)
        except (IndexError, struct.error):
            continue
        if rcode in (0, 3):
            return rcode, addrs
        # SERVFAIL, REFUSED and the like say nothing about the domain
    return None


def _skip_name(data: bytes, i: int) -> int:
    while True:
        n = data[i]
        if n == 0:
            return i + 1
        if n & 0xC0 == 0xC0:  # compression pointer ends the name
            return i + 2
        i += 1 + n


def parse(data: bytes) -> tuple[int, int]:
    """(rcode, address records in the answer). Only A and AAAA count: an alias (CNAME)
    to a name with no address leaves a site with nowhere to connect."""
    flags, qd, an = struct.unpack(">HHH", data[2:8])
    if flags & 0x0200:  # truncated: there was an answer too big for UDP
        return 0, 1
    i = 12
    for _ in range(qd):
        i = _skip_name(data, i) + 4
    addrs = 0
    for _ in range(an):
        i = _skip_name(data, i)
        rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", data[i:i + 10])
        i += 10 + rdlen
        addrs += rtype in (_A, _AAAA)
    return flags & 0xF, addrs


def _one(host: str, server: str) -> str:
    a = ask(host, _A, server)
    if a is None:
        return "error"
    if a[0] == 3:
        return "gone"
    if a[1]:
        return "ok"
    b = ask(host, _AAAA, server)
    if b is None:
        return "error"
    return "ok" if b[0] == 0 and b[1] else "gone"


def status(host: str) -> str:
    """"ok", "gone" (no such name, or no address, per two resolvers) or "error"."""
    try:
        servers = nameservers()
        first = _one(host, servers[0])
        if first != "gone" or len(servers) < 2:
            return first
        second = _one(host, servers[1])
        # a second resolver that can't be reached leaves the first's NXDOMAIN standing
        return "ok" if second == "ok" else "gone"
    except UnicodeError:
        return "error"
