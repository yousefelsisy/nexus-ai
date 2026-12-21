"""Budget module for NEXUS AI.

Provides budget configuration and enforcement for companies and employees.
"""

from app.budgets.router import router as budget_router
from app.budgets.service import BudgetCheckResult, BudgetService

__all__ = ["BudgetCheckResult", "BudgetService", "budget_router"]
