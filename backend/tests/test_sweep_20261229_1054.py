"""Regressions from the 2026-12-29 10:54 real-use backend sweep.

Unbounded-field audit continued (live HTTP): MCP command/args/url/secret
(200k/5000 args stored), schedule task_template string (200k prompt
stored, later a task bypassing the prompt cap), simulation options
(200k stored), push-subscribe keys, grant constraint lists (5000
paths), agent-action payload, office layout item strings, and the
memory GET search query (8k accepted; POST caps q at 500) were all
unbounded while sibling fields carry caps. Concurrent identical
DELETEs (provider/department/project/memory/schedule) all returned
200 instead of exactly one 200 and the rest 404.
"""

import pytest
from pydantic import ValidationError

from app.actions.router import AgentActionPayload, ProposalDecision
from app.admin_board.router import ActionIn
from app.employees.router import EmployeeCreate
from app.errors import ValidationError as ApiValidationError
from app.features7.router import ScheduleCreate, SimulationCreate, SubscribeIn
from app.office.layout import OfficeLayoutData
from app.office.router import LayoutUpdateBody
from app.tools.router import (
    ExecuteRequest,
    McpServerCreate,
    McpServerUpdate,
    _normalize_grant_constraints,
)

BIG = "x" * 200_000


def test_mcp_fields_capped():
    with pytest.raises(ValidationError):
        McpServerCreate(name="m", transport="stdio", command=BIG)
    with pytest.raises(ValidationError):
        McpServerCreate(name="m", transport="stdio", command="echo", args=[BIG])
    with pytest.raises(ValidationError):
        McpServerCreate(name="m", transport="stdio", command="echo", args=["a"] * 5000)
    with pytest.raises(ValidationError):
        McpServerCreate(name="m", transport="http", url="http://127.0.0.1/" + "a" * 100_000)
    with pytest.raises(ValidationError):
        McpServerCreate(name="m", transport="http", url="http://127.0.0.1/mcp", secret_value=BIG)
    with pytest.raises(ValidationError):
        McpServerUpdate(command="x" * 4097)
    ok = McpServerCreate(name="m", transport="stdio", command="npx", args=["-y", "server"])
    assert ok.command == "npx"


def test_schedule_template_capped():
    with pytest.raises(ValidationError):
        ScheduleCreate(name="S", cron_or_time="09:00", employee_id="e", task_template=BIG)
    with pytest.raises(ValidationError):
        ScheduleCreate(
            name="S", cron_or_time="09:00", employee_id="e",
            task_template={"title": "T", "prompt": BIG},
        )
    ok = ScheduleCreate(
        name="S", cron_or_time="09:00", employee_id="e",
        task_template={"title": "T", "prompt": "do the thing"},
    )
    assert ok.task_template["prompt"] == "do the thing"


def test_simulation_options_and_subscribe_keys_capped():
    with pytest.raises(ValidationError):
        SimulationCreate(title="Sim", options=[BIG])
    with pytest.raises(ValidationError):
        SimulationCreate(title="Sim", options=[{"name": "o", "detail": BIG}])
    assert SimulationCreate(title="Sim", options=["a", {"name": "b"}]).options
    with pytest.raises(ValidationError):
        SubscribeIn(endpoint="https://push.example/x", keys={"k": BIG})
    assert SubscribeIn(endpoint="https://push.example/x", keys={"p256dh": "BAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}).keys


def test_grant_constraint_lists_capped():
    with pytest.raises(ApiValidationError):
        _normalize_grant_constraints(
            "filesystem.read", {"access": "restricted", "paths": ["/tmp"] * 5000}
        )
    with pytest.raises(ApiValidationError):
        _normalize_grant_constraints(
            "web.fetch", {"access": "restricted", "domains": ["example.com"] * 5000}
        )
    with pytest.raises(ApiValidationError):
        _normalize_grant_constraints(
            "filesystem.read", {"access": "restricted", "paths": ["/tmp/" + "a" * 100_000]}
        )
    ok = _normalize_grant_constraints(
        "filesystem.read", {"access": "restricted", "paths": ["/tmp/work"]}
    )
    assert ok == {"access": "restricted", "paths": ["/tmp/work"]}


def test_action_payloads_and_notes_capped():
    with pytest.raises(ValidationError):
        AgentActionPayload(employee_id="e", action="create_department", payload={"name": BIG})
    with pytest.raises(ValidationError):
        ProposalDecision(decision="reject", note=BIG)
    with pytest.raises(ValidationError):
        ActionIn(company_id="c", kind="approval", item_id="i", decision="approve", note=BIG)
    assert AgentActionPayload(employee_id="e", action="create_department", payload={"name": "Ops"})


def test_office_layout_strings_capped():
    with pytest.raises(ValidationError):
        OfficeLayoutData(rooms=[{"id": "r", "name": BIG, "x": 0, "y": 0, "w": 4, "h": 4}])
    with pytest.raises(ValidationError):
        OfficeLayoutData(theme={"floor_color": BIG, "wall_color": "#fff", "desk_color": "#fff"})
    with pytest.raises(ValidationError):
        LayoutUpdateBody(layout=" " * 5_000_000, version=1)
    assert OfficeLayoutData(rooms=[{"id": "r", "name": "Focus", "x": 0, "y": 0, "w": 4, "h": 4}])


def test_execute_args_capped():
    # memory_scopes are deduplicated to the 4 valid scopes on save
    # (test_sweep_20261229_0654), so stored size is already bounded.
    assert EmployeeCreate(name="E", role="w", memory_scopes=["company"] * 50).memory_scopes == ["company"]
    with pytest.raises(ValidationError):
        ExecuteRequest(employee_id="e", tool_name="code.execute", args={"code": BIG})
    assert ExecuteRequest(employee_id="e", tool_name="code.execute", args={"code": "print(1)"})
