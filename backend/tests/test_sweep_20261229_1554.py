"""Regressions from the 2026-12-29 15:54 real-use backend sweep.

1. Blank-row names: the invisible-name guard only rejected format /
   separator categories, so a company or employee named with a Braille
   blank, a Hangul filler, a lone variation selector or a lone
   combining mark was accepted and rendered as an empty row.
2. Skill ZIP with duplicate entry names: zipfile reads by name
   resolve to the last duplicate, so a zip listing SKILL.md twice
   silently imported the second copy. Backup import already rejects
   duplicates; skill import now does too.
3. Impossible cron dates ("0 0 31 4 *", "0 0 30 2 *") passed the
   per-field bounds check and stored a schedule that can never fire.
"""

import io
import time
import zipfile

import pytest

from app.features7.router import _validate_cron_or_time
from app.skills.service import extract_zip_skill
from app.text_validation import clean_display_name


def _setup(client):
    email = f"sweep1554_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    company_id = client.post(
        "/companies", json={"name": "Sweep 1554 Co"}, headers=headers
    ).json()["id"]
    return headers, company_id


@pytest.mark.parametrize(
    "name",
    [
        "\u2800",  # Braille blank (So, empty glyph)
        "\u2800" * 3,
        "\u3164",  # Hangul filler (Lo, empty glyph)
        "\uffa0",  # halfwidth Hangul filler
        "\u115f",  # Hangul choseong filler
        "\u1160",  # Hangul jungseong filler
        "\ufe0f",  # lone variation selector (Mn)
        "\u0301",  # lone combining acute (Mn)
    ],
)
def test_blank_glyph_names_rejected(name):
    with pytest.raises(ValueError):
        clean_display_name(name)


@pytest.mark.parametrize(
    "name",
    [
        "\u1f468\u200d\u1f469\u200d\u1f467\u200d\u1f466",  # ZWJ emoji sequence
        "\u1f680",
        "\u0634\u0631\u0643\u0629",
        "\u0645\u064f\u062d\u064e\u0645\u064e\u0651\u062f",  # Arabic with harakat (Mn on base letters)
        "e\u0301",  # combining mark on a base letter
        "Nexus",
    ],
)
def test_visible_names_still_accepted(name):
    assert clean_display_name(name) == name.strip()


def test_blank_company_and_employee_names_rejected_via_api(client):
    headers, company_id = _setup(client)
    resp = client.post("/companies", json={"name": "\u2800"}, headers=headers)
    assert resp.status_code == 422, resp.text
    resp = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "\u3164", "role": "Dev"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


def _zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


def test_skill_zip_duplicate_entries_rejected():
    blob = _zip_bytes([("SKILL.md", "# First\none"), ("SKILL.md", "# Second\ntwo")])
    with pytest.raises(ValueError, match="duplicate"):
        extract_zip_skill(blob)


def test_skill_zip_normal_still_imports():
    blob = _zip_bytes([("SKILL.md", "# Good\nDo things."), ("notes.txt", "extra")])
    text, extra = extract_zip_skill(blob)
    assert "Good" in text
    assert "extra" in extra


@pytest.mark.parametrize(
    "expr",
    ["0 0 31 4 *", "0 0 30 2 *", "0 0 31 6 *", "0 0 31 4,6,9,11 *"],
)
def test_cron_impossible_date_rejected(expr):
    with pytest.raises(Exception):
        _validate_cron_or_time(expr)


@pytest.mark.parametrize(
    "expr",
    [
        "0 0 29 2 *",  # leap day is real
        "0 0 31 1 *",
        "0 0 31 * *",  # some months have 31 days
        "0 0 * 4 *",
        "0 0 31 4 1",  # restricted day-of-week still fires (cron OR)
        "*/15 9-17 * * 1-5",
        "09:00",
    ],
)
def test_cron_possible_dates_still_accepted(expr):
    assert _validate_cron_or_time(expr)
