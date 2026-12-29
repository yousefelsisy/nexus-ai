import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class ToolGrant(Base):
    __tablename__ = "tool_grants"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "tool_name", "company_id",
            name="uq_tool_grants_employee_tool_company",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    constraints: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )  # JSON text: {"paths": [...], "domains": [...], "commands": [...]}
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=None, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )

    employee = relationship("Employee", backref="tool_grants")
    company = relationship("Company", backref="tool_grants")
    owner = relationship("User", backref="tool_grants")
