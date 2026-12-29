"""Regressions from the 2026-12-29 12:54 real-use backend sweep.

Provider base URLs with an out-of-range port (``:0``, ``:99999``) were
accepted and stored, because ``urlparse`` only range-checks the port
when ``.port`` is accessed and the validators never did; the bad URL
then failed at probe/task time with a confusing connection error
instead of a clear validation message at save time. The same gap
existed in the shared outbound-URL check (HTTP MCP servers) and the
push-subscribe endpoint check.
"""

import pytest

from app.errors import ValidationError as ApiValidationError
from app.netenv import outbound_url_error
from app.providers.router import validate_provider_url


class _Admin:
    is_admin = True


class _User:
    is_admin = False


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:0/v1",
        "http://127.0.0.1:65536/v1",
        "http://127.0.0.1:99999/v1",
        "http://127.0.0.1:abc/v1",
        "https://api.example.com:99999/v1",
    ],
)
def test_provider_url_rejects_out_of_range_port(url):
    with pytest.raises(ApiValidationError):
        validate_provider_url(url, _Admin())


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:65535/v1",
        "http://127.0.0.1:11434/v1",
        "https://api.example.com/v1",
        "https://api.example.com:443/v1",
    ],
)
def test_provider_url_accepts_valid_port(url):
    assert validate_provider_url(url, _Admin()) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:0/mcp",
        "http://127.0.0.1:99999/mcp",
        "https://mcp.example.com:abc/mcp",
    ],
)
def test_outbound_url_error_rejects_out_of_range_port(url):
    assert outbound_url_error(url, allow_local=True, label="MCP server URL") is not None


def test_outbound_url_error_accepts_valid_port():
    assert (
        outbound_url_error(
            "http://127.0.0.1:8080/mcp", allow_local=True, label="MCP server URL"
        )
        is None
    )
    assert (
        outbound_url_error("https://mcp.example.com/mcp", allow_local=False)
        is None
    )
