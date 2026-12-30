"""Regressions from the 2026-12-30 11:54 real-use backend sweep.

A client that hung up mid-body (Content-Length larger than the bytes
sent, then close -- a phone dropping off Wi-Fi mid-upload) raised
starlette's ClientDisconnect out of the lone-surrogate guard
middleware, which reads the JSON body before routing. It surfaced as
an unhandled-exception 500 traceback in the server log. Disconnects
while reading a body are now a quiet 400, both in that middleware
and in the global exception handler (form login, backup import and
other body-reading paths).
"""

import json

from starlette.requests import ClientDisconnect

from app.main import app, unhandled_exception_handler


async def _call_app(scope, messages):
    sent = []
    queue = list(messages)

    async def receive():
        if queue:
            return queue.pop(0)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    return sent


def _scope(path, content_type, content_length):
    return {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"127.0.0.1"),
            (b"content-type", content_type.encode()),
            (b"content-length", str(content_length).encode()),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 80),
    }


async def test_disconnect_mid_json_body_is_quiet_400():
    scope = _scope("/companies", "application/json", 9999)
    sent = await _call_app(
        scope,
        [
            {"type": "http.request", "body": b'{"name": "x"', "more_body": True},
            {"type": "http.disconnect"},
        ],
    )
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 400


async def test_disconnect_before_any_body_is_quiet_400():
    scope = _scope("/companies", "application/json", 50)
    sent = await _call_app(scope, [{"type": "http.disconnect"}])
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 400


async def test_unhandled_handler_maps_disconnect_to_400():
    class _Req:
        class url:
            path = "/auth/login"

    response = await unhandled_exception_handler(_Req(), ClientDisconnect())
    assert response.status_code == 400
    assert json.loads(response.body)["detail"]


async def test_unhandled_handler_still_500_for_real_errors():
    class _Req:
        class url:
            path = "/companies"

    response = await unhandled_exception_handler(_Req(), RuntimeError("boom"))
    assert response.status_code == 500


def test_normal_json_request_unaffected(client):
    r = client.post(
        "/auth/register",
        json={"email": "sweep1154@example.com", "password": "password123"},
    )
    assert r.status_code in (200, 201)
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = client.post("/companies", json={"name": "Still Works"}, headers=headers)
    assert r.status_code in (200, 201)
    # Lone-surrogate guard still rejects.
    r = client.post(
        "/companies",
        content=b'{"name": "bad \\ud800"}',
        headers={**headers, "Content-Type": "application/json"},
    )
    assert r.status_code == 422
