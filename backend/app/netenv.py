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


def is_local_host(host: str | None) -> bool:
    host = (host or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".local", ".internal")):
        return True
    ip = literal_ip(host)
    return ip is not None and not ip.is_global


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
        "fc00::/7",
        "fe80::/10",
    )
]


def _ip_is_nonpublic(ip) -> bool:
    return any(ip.version == net.version and ip in net for net in _NONPUBLIC_NETS)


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
    if not host or literal_ip(host) is not None:
        return False
    # Embedded-IP hostnames (127.0.0.1.nip.io, 192-168-1-1.sslip.io)
    # name their target in the hostname itself; catch them even
    # where local DNS is a fake-IP proxy that masks the real answer.
    import re

    for m in re.finditer(r"(?:^|[.-])(\d{1,3})[.-](\d{1,3})[.-](\d{1,3})[.-](\d{1,3})(?:[.-]|$)", host):
        with contextlib.suppress(ValueError):
            if _ip_is_nonpublic(ipaddress.ip_address(".".join(m.groups()))):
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
