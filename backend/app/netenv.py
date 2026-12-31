"""Outbound HTTP environment handling (proxy + CA bundle).

httpx ``trust_env=True`` parses every proxy-related variable, including
``NO_PROXY`` entries it cannot handle (e.g. bare IPv6 addresses), and
raises ``InvalidURL`` before any request is made — silently breaking
features like the update check on proxied networks. ``trust_env=False``
alone breaks the same networks the other way: no proxy at all.

So: read only the variables we need, explicitly. An operator-configured
proxy (``https_proxy``/``http_proxy``) and CA bundle (``SSL_CERT_FILE`` /
``REQUESTS_CA_BUNDLE``) are honoured for public targets; local/private
targets (Ollama, FreeLLMAPI, LAN MCP servers) always connect directly,
and simple ``NO_PROXY`` suffix entries are respected.
"""

import contextlib
import ipaddress
import os
import socket
import ssl
from urllib.parse import urlparse


def literal_ip(host: str):
    """IP for literal hosts, including inet_aton forms (2130706433,
    0x7f000001, 0177.0.0.1, 127.1) that ipaddress rejects but the
    resolver accepts. None for real hostnames."""
    with contextlib.suppress(ValueError):
        return ipaddress.ip_address(host)
    if host and all(c in "0123456789abcdefx." for c in host.lower()):
        with contextlib.suppress(OSError):
            return ipaddress.ip_address(socket.inet_aton(host))
    return None


# IPv6 transition/translation forms that embed an IPv4 address.
# ipaddress reports e.g. 64:ff9b::127.0.0.1 (NAT64 well-known
# prefix, RFC 6052) and ::127.0.0.1 (IPv4-compatible) as
# is_global=True, so a plain is_global check classified them as
# public and a non-admin could store them as provider/MCP/push
# URLs pointing at loopback/LAN through a NAT64 translator
# (sweep 2026-12-31 08:44 backend). The dotted form slipped past
# while the hex form (64:ff9b::7f00:1) was caught only by accident
# (no dot -> single-label rule).
_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_USE = ipaddress.ip_network("64:ff9b:1::/48")
_IPV4_COMPATIBLE = ipaddress.ip_network("::/96")


def embedded_ipv4(ip):
    """IPv4 embedded in a transition/translation IPv6, or None."""
    if getattr(ip, "version", None) != 6:
        return None
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip in _NAT64_WELL_KNOWN or ip in _IPV4_COMPATIBLE:
        return ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    if ip.sixtofour is not None:
        return ip.sixtofour
    if ip.teredo is not None:
        return ip.teredo[1]
    return None


def _embedded_is_nonpublic(ip) -> bool:
    """True when an embedded IPv4 is not a public address.

    198.18.0.0/15 stays allowed: fake-IP proxy DNS legitimately
    answers there (see _NONPUBLIC_NETS note below), including via
    DNS64 synthesis.
    """
    embedded = embedded_ipv4(ip)
    if embedded is None or embedded.is_global:
        return False
    return embedded not in ipaddress.ip_network("198.18.0.0/15")


def ip_is_local(ip) -> bool:
    """Literal-IP local/private classification incl. embedded forms."""
    if ip in _NAT64_LOCAL_USE or ip in _IPV4_COMPATIBLE:
        # Local-use NAT64 is never a public target; the compatible
        # range is reserved (covers :: and ::1 too).
        return True
    return not ip.is_global or _embedded_is_nonpublic(ip)


# Public wildcard-DNS names that always resolve to loopback
# (lvh.me / localtest.me and every subdomain). The resolved-host
# check cannot see them behind a fake-IP proxy DNS, which answers
# a public-looking 198.18.x address for every name, so they must be
# classified by name (cycle hunt 2026-12-31 00:21).
_LOOPBACK_ALIAS_SUFFIXES = (
    "lvh.me",
    "localtest.me",
    "vcap.me",
    "traefik.me",
    "fuf.me",
)


def _embedded_ip_host(host: str):
    """IP named inside a wildcard-DNS hostname, or None.

    Covers dotted/dashed quads (127.0.0.1.nip.io,
    192-168-1-1.sslip.io) and the single-label decimal/hex forms
    (2130706433.nip.io, 0x7f000001.sslip.io) that the dotted-quad
    scan missed.
    """
    import re

    # Dotted/dashed quads, including octal (0177.0.0.1.nip.io) and
    # hex (0x7f.0.0.1.nip.io) octets: inet_aton parses those the
    # way the resolver does, where a decimal read of 0177 gave a
    # global 177.x and the host counted as public (mega sweep
    # 2026-12-31, cycle A).
    for m in re.finditer(
        r"(?:^|[.-])((?:0x[0-9a-f]+|[0-9a-f]{1,4})[.-](?:0x[0-9a-f]+|[0-9a-f]{1,4})"
        r"[.-](?:0x[0-9a-f]+|[0-9a-f]{1,4})[.-](?:0x[0-9a-f]+|[0-9a-f]{1,4}))(?:[.-]|$)",
        host,
    ):
        parts = re.split(r"[.-]", m.group(1))
        # Bare-hex quad (7f.0.0.1.nip.io): wildcard-DNS services
        # also parse hex octets without the 0x prefix, so a quad
        # containing a-f letters is hex throughout (mega sweep
        # 2026-12-31, cycle B). A pure-digit quad keeps the
        # decimal/octal reading above.
        bare_hex = any(any(c in "abcdef" for c in p) for p in parts)
        if bare_hex and not host.endswith(
            ("nip.io", "sslip.io", "xip.io", "traefik.me", "vcap.me", "fuf.me")
        ):
            # a.b.c.d.example.com is just subdomains; only the
            # wildcard-DNS services decode bare-hex quads.
            continue
        octets = []
        for part in parts:
            try:
                if part.startswith("0x") or bare_hex:
                    value = int(part, 16)
                elif len(part) > 1 and part.startswith("0"):
                    value = int(part, 8)
                else:
                    value = int(part, 10)
            except ValueError:
                octets = []
                break
            if not 0 <= value <= 255:
                octets = []
                break
            octets.append(value)
        if len(octets) == 4:
            return ipaddress.ip_address(bytes(octets))
    # Single-label forms under every wildcard-DNS suffix, including
    # bare 8-digit hex (7f000001.sslip.io) and a subdomain prefix.
    m = re.match(
        r"^(?:[^.]+\.)?(0x[0-9a-f]+|[0-9a-f]{8}|\d+)"
        r"\.(?:nip\.io|sslip\.io|xip\.io|traefik\.me|vcap\.me|fuf\.me)$",
        host,
    )
    if m:
        label = m.group(1)
        with contextlib.suppress(OSError, ValueError):
            if len(label) == 8 and any(c in "abcdef" for c in label):
                return ipaddress.ip_address(int(label, 16))
            return ipaddress.ip_address(socket.inet_aton(label))
    return None


def is_local_host(host: str | None) -> bool:
    host = (host or "").lower().rstrip(".")
    # Literal IPs first: a public IPv6 literal has no dot and must
    # not fall into the single-label-hostname rule below, and
    # NAT64/compatible forms embedding loopback/LAN must count as
    # local in every spelling (dotted or hex).
    _literal = literal_ip(host) if host else None
    if _literal is not None:
        return ip_is_local(_literal)
    # *.localhost is loopback too (RFC 6761): sub.localhost was
    # classified public, so a non-admin could create an https
    # provider for it and the server connected to the local service
    # (cycle hunt 2026-12-30 23:54, verified live against a loopback
    # mock).
    if (
        not host
        # A single-label hostname (db, redis, intranet, metadata)
        # is never a public FQDN: it resolves via search domains /
        # container & Kubernetes service discovery, i.e. the local
        # network (mega sweep 2026-12-31, cycle B). Admin-owned
        # local providers may still use one.
        or "." not in host
        or host in ("localhost", "home.arpa")
        or host.endswith(
            (
                ".localhost",
                ".local",
                ".internal",
                ".home.arpa",
                ".lan",
                ".home",
                ".localdomain",
                ".intranet",
                # Kubernetes service DNS (api.svc,
                # api.default.svc.cluster.local) and Consul.
                ".svc",
                ".cluster",
                ".consul",
            )
        )
        or host in _LOOPBACK_ALIAS_SUFFIXES
        or host.endswith(tuple("." + s for s in _LOOPBACK_ALIAS_SUFFIXES))
    ):
        return True
    ip = _embedded_ip_host(host)
    return ip is not None and ip_is_local(ip)


def url_host_is_local(url: str) -> bool:
    """True when the URL host is localhost/.local/.internal or a literal
    non-global IP (any resolver-accepted form). Hostnames that merely
    resolve to private addresses are not caught here; see
    resolved_host_is_nonpublic."""
    try:
        host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    except ValueError:  # malformed IPv6 literal
        return False
    return bool(host) and is_local_host(host)


def invalid_bracketed_host(parsed) -> bool:
    """True for a bracketed host that is not a valid IP literal.

    RFC 3986 reserves [...] for IP literals, but urlparse happily
    accepts the future-IP-literal form (https://[v7.a]/v1): the host
    classified as a public name, was stored for providers/MCP, and
    only failed at call time ("Invalid IPv6 address" 503 on probe).
    No HTTP stack can ever connect to it (sweep 2026-12-31 06:54).
    """
    netloc = parsed.netloc or ""
    host_part = netloc.rsplit("@", 1)[-1]
    if not host_part.startswith("["):
        return False
    try:
        ipaddress.ip_address(parsed.hostname or "")
    except ValueError:
        return True
    return False


def outbound_url_error(url: str, *, allow_local: bool, label: str = "URL") -> str | None:
    """SSRF / secret-leak shape check for user-configured outbound URLs
    (provider base URLs, HTTP MCP servers). Local/private targets are
    instance-admin only; public targets must be https so any bearer
    secret is never sent in plaintext. Returns an error or None."""
    # urlparse silently strips tab/CR/LF anywhere in the URL, so a
    # stored "https://exa\tmple.com" or ".../v1\nInjected: 1" would
    # parse as a different URL than the one displayed/stored, and
    # other HTTP stacks normalise it differently again. Reject
    # control characters and spaces outright.
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in (url or "").strip()):
        return f"{label} must not contain control characters or spaces"
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:  # malformed IPv6 literal raised a 500 (sweep 2026-12-30 13:54)
        return f"{label} must be an http(s) URL with a host"
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return f"{label} must be an http(s) URL with a host"
    # A percent-encoded host (%31%32%37.0.0.1, 127.0.0.1%09) is not
    # a valid hostname; httpx/DNS here refuse it, but a proxy or
    # another HTTP stack may percent-decode it to loopback, so the
    # plain-loopback refusal must not be bypassable by encoding
    # (sweep 2026-12-31 04:54 backend). Real hostnames never
    # contain '%'; IPv6 zone ids (%25eth0) are local-only anyway.
    if "%" in parsed.hostname:
        return f"{label} host must not be percent-encoded"
    if invalid_bracketed_host(parsed):
        return f"{label} must be an http(s) URL with a host"
    if parsed.username or parsed.password:
        return f"{label} must not contain embedded credentials"
    # urlparse only range-checks the port when .port is accessed, so
    # :0 / :99999 used to be stored and fail later at call time
    # (sweep 2026-12-29 12:54).
    try:
        port = parsed.port
    except ValueError:
        return f"{label} port must be between 1 and 65535"
    if port is not None and not 1 <= port <= 65535:
        return f"{label} port must be between 1 and 65535"
    if url_host_is_local(url):
        if not allow_local:
            return f"Local/private {label} URLs require the instance admin"
    elif parsed.scheme != "https":
        return f"Public {label} URLs must use https"
    return None


# Networks that must never be reached via a public hostname:
# loopback, RFC1918 LAN, link-local (incl. cloud metadata
# 169.254.169.254), unspecified/software scope, IPv6 ULA/link-local.
# Deliberately NOT "not ip.is_global": that also flags 198.18.0.0/15
# (benchmark range, used as fake-IP by common proxy setups — public
# names legitimately resolve there and route via the proxy) and
# documentation ranges, which broke every public provider on such
# networks.
_NONPUBLIC_NETS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "::/128",
        "fc00::/7",
        "fe80::/10",
        # Local-use NAT64: never a public target, whatever IPv4
        # spelling it embeds (RFC 6052 /48 embedding or naive
        # low-32-bits form).
        "64:ff9b:1::/48",
    )
]


def _ip_is_nonpublic(ip) -> bool:
    if any(ip.version == net.version and ip in net for net in _NONPUBLIC_NETS):
        return True
    # Resolved answers in transition form (NAT64/mapped/6to4/
    # Teredo/compatible embedding loopback/LAN) are nonpublic even
    # though the outer address matches no net above and ipaddress
    # may call it global.
    if getattr(ip, "version", None) == 6 and ip in _IPV4_COMPATIBLE:
        return True
    return _embedded_is_nonpublic(ip)


async def resolved_host_is_nonpublic(url: str) -> bool:
    """True when the URL hostname resolves to a loopback/LAN address.

    Catches public names pointing at loopback/LAN (DNS-based SSRF) at
    call time. Resolution failure returns False: the real request will
    fail on its own, and a TOCTOU window remains regardless.
    """
    import asyncio

    try:
        host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    except ValueError:  # malformed IPv6 literal: block rather than allow
        return True
    if not host:
        return False
    if is_local_host(host):
        return True
    if literal_ip(host) is not None:
        return False
    # Embedded-IP hostnames (127.0.0.1.nip.io, 192-168-1-1.sslip.io,
    # 2130706433.nip.io) name their target in the hostname itself;
    # catch them even where local DNS is a fake-IP proxy that masks
    # the real answer (is_local_host covers the non-global ones;
    # this also covers embedded addresses in the nonpublic nets).
    embedded = _embedded_ip_host(host)
    if embedded is not None and _ip_is_nonpublic(embedded):
        return True
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except OSError:
        return False
    for info in infos:
        with contextlib.suppress(ValueError):
            if _ip_is_nonpublic(ipaddress.ip_address(info[4][0])):
                return True
    return False


async def provider_call_blocked_reason(owner_user_id: str, base_url: str) -> str | None:
    """Call-time SSRF re-check for a stored provider connection.

    Create/patch/probe validate the URL, but a row created before the
    resolved-host check existed (or whose DNS has since changed to a
    loopback/LAN answer) must not be called from task/chat/meeting
    execution either: that would send the owner's stored key to a
    local service. Admin-owned local providers (Ollama) stay allowed.
    A TOCTOU window remains (httpx re-resolves); this narrows it to a
    race instead of a standing hole.
    """
    from app.auth import get_user_by_id

    owner = await get_user_by_id(owner_user_id)
    if owner and getattr(owner, "is_admin", False):
        return None
    err = outbound_url_error(base_url, allow_local=False, label="provider")
    if err:
        return err
    if await resolved_host_is_nonpublic(base_url):
        return "Local/private provider URLs require the instance admin"
    return None


def _no_proxy_match(host: str) -> bool:
    entries = (os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or "").split(",")
    for entry in entries:
        entry = entry.strip().lower().lstrip(".").split(":")[0].strip("[]")
        if entry and (host == entry or host.endswith("." + entry)):
            return True
    return False


def proxy_kwargs(url: str | None = None) -> dict:
    """httpx kwargs: explicit proxy/CA for public targets, direct otherwise.

    Always includes ``trust_env=False`` so httpx never re-parses the
    environment itself.
    """
    kwargs: dict = {"trust_env": False}
    ca_bundle = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if ca_bundle:
        kwargs["verify"] = ssl.create_default_context(cafile=ca_bundle)
    try:
        parsed = urlparse(url or "")
    except ValueError:  # malformed IPv6 literal
        return kwargs
    host = (parsed.hostname or "").lower()
    if host and (is_local_host(host) or _no_proxy_match(host)):
        return kwargs
    if parsed.scheme == "http":
        proxy = os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY")
    else:
        proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
    proxy = proxy or os.environ.get("all_proxy") or os.environ.get("ALL_PROXY")  # noqa: SIM112 lowercase proxy vars are the convention
    if proxy:
        kwargs["proxy"] = proxy
    return kwargs


_FORWARDED_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded")


def has_forwarded_headers(request) -> bool:
    """True when the request claims to arrive via a proxy.

    NEXUS AI is never deployed behind a reverse proxy (loopback or
    LAN direct), and browsers/phones never send these headers, so
    their presence means the client is asserting an identity we
    cannot verify. uvicorn's default proxy-header handling trusts
    X-Forwarded-For from a loopback peer and rewrites
    ``request.client.host`` to the asserted value, which let a
    local/LAN client rotate the header to mint a fresh rate-limit
    bucket per guess (login, register, pairing). Launch points now
    pass ``proxy_headers=False``; this check is the in-app backstop
    for a manually launched uvicorn with defaults.
    """
    headers = getattr(request, "headers", None)
    if headers is None:
        return False
    return any(headers.get(name) for name in _FORWARDED_HEADERS)


def rate_limit_host(request) -> str:
    """Bucket key for auth rate limits.

    Forwarded-header requests all share one bucket: the asserted
    address is unverifiable, so rotating it must not reset the
    counter. Direct requests keep their real peer address.
    """
    if has_forwarded_headers(request):
        return "forwarded"
    client = getattr(request, "client", None)
    return client.host if client else "?"
