"""Regressions from the 2026-12-29 09:54 real-use backend sweep.

Unbounded-field hunt (live HTTP): company create accepted a
200,000-character description (update caps it at 5,000), provider
create/update accepted a 10,000-character name and base URL and a
100,000-character secret, and task create accepted
``estimated_cost_usd=1e308`` while every budget/cap field is bounded
at 1e9. All now carry the same caps as the rest of the API.
"""

import pytest
from pydantic import ValidationError

from app.companies.router import CompanyCreate, CompanyUpdate
from app.providers.router import ProviderCreate, ProviderUpdate
from app.tasks.router import TaskCreate


def test_company_description_capped_on_create_like_update():
    with pytest.raises(ValidationError):
        CompanyCreate(name="A", description="d" * 200_000)
    with pytest.raises(ValidationError):
        CompanyCreate(name="A", description="d" * 5_001)
    assert CompanyCreate(name="A", description="d" * 5_000).description == "d" * 5_000
    assert CompanyUpdate(description="d" * 5_000).description == "d" * 5_000
    assert CompanyCreate(name="A").description is None


def test_provider_fields_capped():
    with pytest.raises(ValidationError):
        ProviderCreate(name="P" * 10_000, base_url="https://example.com/v1")
    with pytest.raises(ValidationError):
        ProviderCreate(name="P", base_url="https://example.com/" + "a" * 10_000)
    with pytest.raises(ValidationError):
        ProviderCreate(
            name="P", base_url="https://example.com/v1", secret="s" * 100_000
        )
    with pytest.raises(ValidationError):
        ProviderUpdate(name="P" * 256)
    with pytest.raises(ValidationError):
        ProviderUpdate(base_url="https://example.com/" + "a" * 2_000)
    with pytest.raises(ValidationError):
        ProviderUpdate(secret="s" * 8_193)
    ok = ProviderCreate(
        name="OpenAI", base_url="https://api.openai.com/v1", secret="sk-test"
    )
    assert ok.name == "OpenAI"
    # Long JWT-style keys still fit.
    assert ProviderUpdate(secret="s" * 8_192).secret == "s" * 8_192
    assert ProviderUpdate(secret=None).secret is None
    assert ProviderUpdate(secret="").secret == ""


def test_task_estimated_cost_bounded_like_budgets():
    with pytest.raises(ValidationError):
        TaskCreate(
            title="T", prompt="x", employee_id="e", estimated_cost_usd=1e308
        )
    with pytest.raises(ValidationError):
        TaskCreate(
            title="T", prompt="x", employee_id="e", estimated_cost_usd=1_000_000_001
        )
    ok = TaskCreate(
        title="T", prompt="x", employee_id="e", estimated_cost_usd=1_000_000_000
    )
    assert ok.estimated_cost_usd == 1_000_000_000
    assert TaskCreate(title="T", prompt="x", employee_id="e").estimated_cost_usd is None
