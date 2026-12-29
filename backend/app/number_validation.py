"""Numeric field validation shared by request schemas.

Pydantic's lax mode coerces JSON booleans to numbers (``true`` -> 1.0),
so a buggy client sending ``{"monthly_budget_usd": true}`` silently
set a $1 budget instead of getting a 422 — and a $1 budget pauses the
company's work. Booleans are not numbers in JSON; reject them before
coercion while keeping ordinary int/float (and numeric-string) input
working exactly as before.
"""

from typing import Annotated

from pydantic import BeforeValidator, Field


def reject_bool(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("must be a number, not a boolean")
    return value


# Optional USD amount: budget / per-task cap / estimated cost.
# Constraints sit on the inner float: on the outer ``float | None``
# pydantic applies ``ge`` to an explicit null and 500s instead of
# clearing the value (explicit-null-clear is a supported PATCH shape).
MoneyOrNone = Annotated[
    Annotated[float, Field(ge=0, le=1_000_000_000, allow_inf_nan=False)] | None,
    BeforeValidator(reject_bool),
    Field(default=None),
]
