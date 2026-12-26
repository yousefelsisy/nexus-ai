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
    host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    return bool(host) and is_local_host(host)


def outbound_url_error(url: str, *, allow_local: bool, label: str = "URL") -> str | None:
    """SSRF / secret-leak shape check for user-configured outbound URLs
    (provider base URLs, HTTP MCP servers). Local/private targets are
    instance-admin only; public targets must be https so any bearer
    secret is never sent in plaintext. Returns an error or None."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return f"{label} must be an http(s) URL with a host"
    if parsed.username or parsed.password:
        return f"{label} must not contain embedded credentials"
    if url_host_is_local(url):
        if not allow_local:
            return f"Local/private {label} URLs require the instance admin"
    elif parsed.scheme != "https":
        return f"Public {label} URLs must use https"
    return None


async def resolved_host_is_nonpublic(url: str) -> bool:
    """True when the URL hostname resolves to any non-global address.

    Catches public names pointing at loopback/LAN (DNS-based SSRF) at
    call time. Resolution failure returns False: the real request will
    fail on its own, and a TOCTOU window remains regardless.
    """
    import asyncio

    host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    if not host or literal_ip(host) is not None:
        return False
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except OSError:
        return False
    for info in infos:
        with contextlib.suppress(ValueError):
            if not ipaddress.ip_address(info[4][0]).is_global:
                return True
    return False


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
    parsed = urlparse(url or "")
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
