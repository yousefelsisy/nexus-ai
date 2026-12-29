"""Budget configuration API endpoints.

Provides endpoints for managing company and employee budget settings.
"""

import structlog
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from app import db
from app.auth import get_current_user
from app.budgets.service import BudgetService
from app.collab.permissions import (
    CompanyRole,
    require_company_role,
)
from app.db import User
from app.errors import (
    NotFoundError,
    ValidationError,
)
from app.models.employee import Employee
from app.number_validation import MoneyOrNone

logger = structlog.get_logger()

router = APIRouter(prefix="/budgets", tags=["budgets"])


class BudgetUpdate(BaseModel):
    # extra="forbid": a typo'd field name (e.g. monthly_cap_usd) must
    # 422, not silently no-op with a 200 that looks like success.
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    monthly_budget_usd: MoneyOrNone


class EmployeeBudgetUpdate(BaseModel):
    # extra="forbid": a typo'd field name (e.g. monthly_cap_usd) must
    # 422, not silently no-op with a 200 that looks like success.
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    per_task_cap_usd: MoneyOrNone


class BudgetInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    company_id: str
    monthly_budget_usd: float | None = None
    current_month_costs_usd: float
    total_costs_usd: float
    budget_percent_used: float


class EmployeeBudgetInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    employee_id: str
    per_task_cap_usd: float | None = None
    current_task_cost_usd: float
    total_costs_usd: float


@router.get("", response_model=BudgetInfo)
async def get_company_budget(
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get company budget configuration and current usage. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        costs = await BudgetService.get_company_costs(session, company_id)
        return BudgetInfo(**costs)


@router.patch("", response_model=BudgetInfo)
async def update_company_budget(
    budget_in: BudgetUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Update company monthly budget. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        if budget_in.monthly_budget_usd is not None and budget_in.monthly_budget_usd < 0:
            raise ValidationError("Budget cannot be negative")
        await BudgetService.update_company_budget(
            session,
            company_id,
            budget_in.monthly_budget_usd,
            clear="monthly_budget_usd" in budget_in.model_fields_set
            and budget_in.monthly_budget_usd is None,
        )

    async with db.async_session_factory() as session:
        costs = await BudgetService.get_company_costs(session, company_id)
        return BudgetInfo(**costs)


@router.get("/employees/{employee_id}", response_model=EmployeeBudgetInfo)
async def get_employee_budget(
    employee_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get employee budget configuration and current usage. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        _emp = await session.get(Employee, employee_id)
        if not _emp or _emp.company_id != company_id:
            raise NotFoundError("Employee not found")
        costs = await BudgetService.get_employee_costs(session, employee_id)
        if not costs:
            raise NotFoundError("Employee not found")
        return EmployeeBudgetInfo(**costs)


@router.patch("/employees/{employee_id}", response_model=EmployeeBudgetInfo)
async def update_employee_budget(
    employee_id: str,
    budget_in: EmployeeBudgetUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Update employee per-task cost cap. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        _emp = await session.get(Employee, employee_id)
        if not _emp or _emp.company_id != company_id:
            raise NotFoundError("Employee not found")
        if budget_in.per_task_cap_usd is not None and budget_in.per_task_cap_usd < 0:
            raise ValidationError("Budget cap cannot be negative")
        await BudgetService.update_employee_budget_cap(
            session,
            employee_id,
            budget_in.per_task_cap_usd,
            clear="per_task_cap_usd" in budget_in.model_fields_set
            and budget_in.per_task_cap_usd is None,
        )

    async with db.async_session_factory() as session:
        costs = await BudgetService.get_employee_costs(session, employee_id)
        return EmployeeBudgetInfo(**costs)


@router.get("/usage", response_model=dict)
async def get_usage_summary(
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get usage summary with all-time and monthly totals. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        company_costs = await BudgetService.get_company_costs(session, company_id)
        # Note: We'd need employee costs aggregated too
        return {
            "company_id": company_id,
            "monthly_budget_usd": company_costs.get("monthly_budget_usd"),
            "monthly_earned_usd": company_costs.get("current_month_costs_usd", 0),
            "all_time_usd": company_costs.get("total_costs_usd", 0),
        }
