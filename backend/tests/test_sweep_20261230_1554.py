"""Regressions from the 2026-12-30 15:54 real-use backend sweep.

- An approved agent action ``create_department`` stored dept_data.color /
  description verbatim: a CSS-ish color (or >5000-char description) then
  made every department list/get/org-chart response 500, because
  DepartmentPublic rejects those values. The action now validates with
  the same limits as the departments API, and DepartmentPublic
  sanitizes pre-existing poisoned rows on read instead of failing.
"""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.actions.router import execute_action
from app.errors import ValidationError
from app.org.router import DepartmentPublic


def _dept(**kw):
    base = {
        "id": "d1",
        "company_id": "c1",
        "name": "Eng",
        "description": None,
        "color": None,
        "head_employee_id": None,
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
    }
    base.update(kw)
    return SimpleNamespace(**base)


def test_poisoned_color_row_reads_as_none():
    pub = DepartmentPublic.model_validate(
        _dept(color="red; background:url(javascript:alert(1))")
    )
    assert pub.color is None


def test_overlong_color_row_reads_as_none():
    pub = DepartmentPublic.model_validate(_dept(color="#" + "f" * 5000))
    assert pub.color is None


def test_valid_color_kept():
    pub = DepartmentPublic.model_validate(_dept(color="#22d3ee"))
    assert pub.color == "#22d3ee"


def test_overlong_description_truncated_on_read():
    pub = DepartmentPublic.model_validate(_dept(description="x" * 9000))
    assert len(pub.description) == 5000


def test_action_rejects_non_hex_color():
    with pytest.raises(ValidationError, match="hex color"):
        asyncio.run(
            execute_action(
                None,
                "c1",
                None,
                "create_department",
                {"dept_data": {"name": "X", "color": "red; background:url(x)"}},
            )
        )


def test_action_rejects_overlong_description():
    with pytest.raises(ValidationError, match="5000"):
        asyncio.run(
            execute_action(
                None,
                "c1",
                None,
                "create_department",
                {"dept_data": {"name": "X", "description": "x" * 5001}},
            )
        )
