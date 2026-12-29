"""Regressions from the 2026-12-29 13:54 real-use backend sweep.

Office layout PUT stored the raw request JSON string after validation,
so unknown keys anywhere in the layout (e.g. decor ``rotation``/``scale``,
or arbitrary nested JSON up to the 2 MB cap) persisted and were echoed
back to every viewer, even though the schema does not define them. The
assign endpoint already stored ``model_dump()``; PUT now does the same.

Layout colors (theme + room/zone/decor) accepted any string up to 32
chars, e.g. ``expression(alert(1))``, which the frontend interpolates
into CSS/SVG fills. The UI only produces hex colors, so non-hex values
are now rejected at save time.
"""

import json
import time

import pytest

from app.office.layout import validate_layout_json


def _setup(client):
    email = f"sweep1354_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    company_id = client.post("/companies", json={"name": "Sweep 1354 Co"}, headers=headers).json()["id"]
    return headers, company_id


def _get_layout(client, headers, company_id):
    resp = client.get(f"/office/{company_id}", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    return data["version"], json.loads(data["layout"])


def _put_layout(client, headers, company_id, version, layout):
    return client.put(
        f"/office/{company_id}",
        json={"layout": json.dumps(layout), "version": version},
        headers=headers,
    )


def test_put_layout_drops_unknown_keys(client):
    headers, company_id = _setup(client)
    version, layout = _get_layout(client, headers, company_id)
    layout["decor"] = [
        {"id": "d1", "kind": "plant", "x": 1, "y": 1, "w": 1, "h": 1,
         "rotation": 720, "scale": -2, "smuggled": {"nested": [1, 2, 3]}}
    ]
    layout["unknown_top_level"] = {"anything": "goes"}
    resp = _put_layout(client, headers, company_id, version, layout)
    assert resp.status_code == 200
    _, stored = _get_layout(client, headers, company_id)
    assert "unknown_top_level" not in stored
    assert stored["decor"][0] == {
        "id": "d1", "kind": "plant", "x": 1, "y": 1, "w": 1, "h": 1, "color": None,
    }


@pytest.mark.parametrize(
    "bad_color",
    ["expression(alert(1))", "url(javascript:alert(1))", "red", "#12", "#12345",
     "#gggggg", " #aabbcc", "#aabbcc ", ""],
)
def test_layout_rejects_non_hex_theme_color(bad_color):
    layout = {"theme": {"floor_color": bad_color, "wall_color": "#a8bdd6", "desk_color": "#b07d4f"}}
    with pytest.raises(ValueError):
        validate_layout_json(json.dumps(layout))


@pytest.mark.parametrize("good_color", ["#abc", "#aabbcc", "#AABBCC", "#aabbccdd"])
def test_layout_accepts_hex_theme_color(good_color):
    layout = {"theme": {"floor_color": good_color, "wall_color": "#a8bdd6", "desk_color": "#b07d4f"}}
    assert validate_layout_json(json.dumps(layout)).theme.floor_color == good_color


def test_put_layout_rejects_non_hex_item_color(client):
    headers, company_id = _setup(client)
    version, layout = _get_layout(client, headers, company_id)
    layout["decor"] = [
        {"id": "d1", "kind": "plant", "x": 1, "y": 1, "w": 1, "h": 1, "color": "red"}
    ]
    resp = _put_layout(client, headers, company_id, version, layout)
    assert resp.status_code == 422
