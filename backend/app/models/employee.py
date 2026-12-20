import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class EmployeeStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"


class EmployeeRank(str, Enum):
    CEO = "ceo"
    DEPARTMENT_HEAD = "department_head"
    TEAM_LEAD = "team_lead"
    SENIOR = "senior"
    MEMBER = "member"
    INTERN = "intern"


class EmployeeTaskScope(str, Enum):
    OWN = "own"
    DEPARTMENT = "department"
    COMPANY = "company"


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(255), nullable=False)
    system_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_connection_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("provider_connections.id"), nullable=True)
    provider_model_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=EmployeeStatus.ACTIVE.value)
    per_task_cap_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_task_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_costs_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # New fields
    department_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("departments.id"), nullable=True, index=True)
    rank: Mapped[str] = mapped_column(String(50), nullable=False, default=EmployeeRank.MEMBER.value)
    manager_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True, index=True)
    memory_scopes: Mapped[str] = mapped_column(Text, nullable=False, default='["company","employee","task"]')
    task_scope: Mapped[str] = mapped_column(String(20), nullable=False, default=EmployeeTaskScope.OWN.value)
    assigner_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True, index=True)
    action_permissions: Mapped[str] = mapped_column(Text, nullable=False, default='{}')
    assigner_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    company = relationship("Company", backref="employees")
    provider_connection = relationship("ProviderConnection", backref="employees")
    owner = relationship("User", backref="employees")
    department = relationship("Department", backref="employees", foreign_keys=[department_id])
    manager = relationship("Employee", remote_side=[id], foreign_keys=[manager_id], backref="direct_reports")
    assigner = relationship("Employee", remote_side=[id], foreign_keys=[assigner_id], backref="assigned_tasks")