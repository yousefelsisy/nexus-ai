"""Budget service for company and employee cost limits.

Enforces:
- Company monthly budget limits
- Employee per-task cost caps
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import BudgetExhaustedError
from app.models.company import Company
from app.models.employee import Employee


@dataclass
class BudgetCheckResult:
    """Result of a budget check."""

    allowed: bool
    reason: str | None = None
    should_pause: bool = False
    pause_reason: str | None = None


class BudgetService:
    """Service for checking and enforcing budget limits."""

    @staticmethod
    async def check_task_can_run(
        session: AsyncSession,
        company_id: str,
        employee_id: str,
        estimated_cost_usd: float | None = None,
    ) -> BudgetCheckResult:
        """
        Check if a task can run based on company and employee budgets.

        Returns:
            BudgetCheckResult with allowed flag and reason if blocked.
        """
        # Get company
        company_stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(company_stmt)).scalar_one_or_none()

        if not company:
            return BudgetCheckResult(allowed=False, reason="Company not found")

        # Get employee
        employee_stmt = select(Employee).where(Employee.id == employee_id)
        employee = (await session.execute(employee_stmt)).scalar_one_or_none()

        if not employee:
            return BudgetCheckResult(allowed=False, reason="Employee not found")

        # Check employee per-task cap
        if employee.per_task_cap_usd is not None:
            current_task_cost = estimated_cost_usd or 0.0
            if current_task_cost > employee.per_task_cap_usd:
                return BudgetCheckResult(
                    allowed=False,
                    reason=f"Estimated cost ${current_task_cost:.4f} exceeds employee cap ${employee.per_task_cap_usd:.4f}",
                    should_pause=False,
                    pause_reason=f"Cost ${current_task_cost:.4f} exceeds per-task cap ${employee.per_task_cap_usd:.4f}",
                )

        # Check company monthly budget
        if company.monthly_budget_usd is not None:
            # Calculate potential total cost
            potential_total = company.current_month_costs_usd + (estimated_cost_usd or 0.0)

            if potential_total >= company.monthly_budget_usd:
                return BudgetCheckResult(
                    allowed=True,
                    should_pause=True,
                    pause_reason=f"Company monthly budget ${company.monthly_budget_usd:.2f} would be exceeded (${potential_total:.2f} projected)",
                )

        return BudgetCheckResult(allowed=True)

    @staticmethod
    async def company_budget_reached(session: AsyncSession, company_id: str) -> bool:
        """True when the company monthly budget is set and reached.

        Tasks pause for approval at this point, but chat and
        meetings spent provider quota with no gate at all (mega
        sweep 2026-12-31, cycle C: budget cap 0 paused the task
        while chat replied and the meeting completed). Callers
        that spend on a provider must check this first.
        """
        company = (
            await session.execute(select(Company).where(Company.id == company_id))
        ).scalar_one_or_none()
        if not company or company.monthly_budget_usd is None:
            return False
        return (company.current_month_costs_usd or 0.0) >= company.monthly_budget_usd

    @staticmethod
    async def record_provider_cost(
        session: AsyncSession,
        company_id: str,
        employee_id: str,
        usage: dict | None,
        model_id: str | None,
    ) -> float:
        """Record a chat/meeting provider call's cost.

        Chat and meeting spend was never counted toward the
        monthly budget, so the cap could be exceeded by any
        amount through those paths alone (cycle C). Token counts
        are sanitized like the task runner's (untrusted payload).
        Caller owns the transaction.
        """
        from app.costs.pricing import CostCalculator

        def _tokens(key: str) -> int:
            value = (usage or {}).get(key, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return 0
            if value != value or value in (float("inf"), float("-inf")) or value <= 0:
                return 0
            return min(int(value), 10_000_000)

        _, _, cost = CostCalculator.calculate_cost(
            _tokens("prompt_tokens"), _tokens("completion_tokens"), model_id or ""
        )
        if cost > 0:
            await BudgetService.record_task_cost(
                session, company_id, employee_id, cost,
                _tokens("prompt_tokens"), _tokens("completion_tokens"),
            )
        return cost

    @staticmethod
    async def record_task_cost(
        session: AsyncSession,
        company_id: str,
        employee_id: str,
        cost_usd: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        """
        Record the cost of a completed task.

        Updates company and employee cumulative costs.
        """
        # Update company costs
        company_stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(company_stmt)).scalar_one_or_none()

        if company:
            company.current_month_costs_usd = (company.current_month_costs_usd or 0.0) + cost_usd
            company.total_costs_usd = (company.total_costs_usd or 0.0) + cost_usd
            session.add(company)

        # Update employee costs
        employee_stmt = select(Employee).where(Employee.id == employee_id)
        employee = (await session.execute(employee_stmt)).scalar_one_or_none()

        if employee:
            employee.current_task_cost_usd = 0.0  # Reset after task completion
            employee.total_costs_usd = (employee.total_costs_usd or 0.0) + cost_usd
            session.add(employee)

        # No commit here: the caller owns the transaction (committing
        # mid task-completion persisted "completed" before auto-capture
        # /notification, and a later failure then re-ran the task).
        await session.flush()

    @staticmethod
    async def get_company_costs(
        session: AsyncSession,
        company_id: str,
    ) -> dict:
        """
        Get cost information for a company.

        Returns dict with monthly_budget, monthly_spent, total_spent, etc.
        """
        stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(stmt)).scalar_one_or_none()

        if not company:
            return {}

        return {
            "company_id": company_id,
            "monthly_budget_usd": company.monthly_budget_usd,
            "current_month_costs_usd": company.current_month_costs_usd or 0.0,
            "total_costs_usd": company.total_costs_usd or 0.0,
            "budget_percent_used": (
                (company.current_month_costs_usd or 0.0) / company.monthly_budget_usd * 100
                if company.monthly_budget_usd
                else 0
            ),
        }

    @staticmethod
    async def get_employee_costs(
        session: AsyncSession,
        employee_id: str,
    ) -> dict:
        """
        Get cost information for an employee.

        Returns dict with per_task_cap, total_spent, etc.
        """
        stmt = select(Employee).where(Employee.id == employee_id)
        employee = (await session.execute(stmt)).scalar_one_or_none()

        if not employee:
            return {}

        return {
            "employee_id": employee_id,
            "per_task_cap_usd": employee.per_task_cap_usd,
            "current_task_cost_usd": employee.current_task_cost_usd or 0.0,
            "total_costs_usd": employee.total_costs_usd or 0.0,
        }

    @staticmethod
    async def update_company_budget(
        session: AsyncSession,
        company_id: str,
        monthly_budget_usd: float | None = None,
        clear: bool = False,
    ) -> Company:
        """Update company monthly budget. clear=True removes the cap."""
        stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(stmt)).scalar_one_or_none()

        if not company:
            raise BudgetExhaustedError("Company not found", details={"company_id": company_id})

        if clear:
            company.monthly_budget_usd = None
        elif monthly_budget_usd is not None:
            company.monthly_budget_usd = monthly_budget_usd

        session.add(company)
        await session.commit()
        await session.refresh(company)

        return company

    @staticmethod
    async def update_employee_budget_cap(
        session: AsyncSession,
        employee_id: str,
        per_task_cap_usd: float | None = None,
        clear: bool = False,
    ) -> Employee:
        """Update employee per-task cost cap. clear=True removes it."""
        stmt = select(Employee).where(Employee.id == employee_id)
        employee = (await session.execute(stmt)).scalar_one_or_none()

        if not employee:
            raise BudgetExhaustedError("Employee not found", details={"employee_id": employee_id})

        if clear:
            employee.per_task_cap_usd = None
        elif per_task_cap_usd is not None:
            employee.per_task_cap_usd = per_task_cap_usd

        session.add(employee)
        await session.commit()
        await session.refresh(employee)

        return employee

    @staticmethod
    def reset_monthly_costs(session: AsyncSession, company_id: str) -> None:
        """Reset monthly costs for a company (called at month boundary)."""
        # This would typically be called by a scheduled job
        pass
