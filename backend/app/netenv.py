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
