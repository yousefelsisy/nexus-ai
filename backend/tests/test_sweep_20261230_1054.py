"""Regressions from the 2026-12-30 10:54 real-use backend sweep.

Memory secret detection had two quadratic regexes (ReDoS): a task
whose provider returned a 2 MB single-token reply froze the whole
server (health checks timed out) for ~63 s in the auto-capture
secret scan, because the URL-password pattern rescanned its scheme
at every offset of the long word-character run. The Set-Cookie
pattern had the same shape with many mentions on one long line.
Both are now bounded/anchored and linear; detection is unchanged.
"""

import time

from app.memory.service import contains_secret


def test_url_password_still_refused():
    assert contains_secret("postgres://user:s3cretpass@db.example.com:5432/app")
    assert contains_secret("redis://:passw0rd@cache.internal:6379/0")
    assert contains_secret("see https://deploy:hunter2hunter2@ci.example.com/x")


def test_plain_urls_still_pass():
    assert not contains_secret("docs at https://example.com/guide/start")
    assert not contains_secret("mirror ftp://files.example.com/pub/readme.txt")


def test_set_cookie_session_still_refused():
    assert contains_secret("Set-Cookie: sessionid=abcdefgh12345678; Path=/; HttpOnly")
    assert contains_secret("set-cookie: theme=dark; auth_token=abcdefgh12345678")


def test_long_word_run_scan_is_fast():
    text = "y" * 2_000_000
    start = time.monotonic()
    contains_secret(text)
    assert time.monotonic() - start < 10


def test_many_set_cookie_mentions_scan_is_fast():
    text = ("set-cookie: a=b; " * 5000) + "x" * 100_000
    start = time.monotonic()
    contains_secret(text)
    assert time.monotonic() - start < 10
