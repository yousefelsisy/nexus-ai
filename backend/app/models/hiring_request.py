import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class HiringRequestStatus(str, Enum):
    OPEN = "open"
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    HIRED = "hired"


class HiringRequest(Base):
    __tablename__ = "hiring_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    requested_by_employee_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("employees.id"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    role_needed: Mapped[str] = mapped_column(String(255), nullable=False)
    department_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("departments.id"), nullable=True, index=True
    )
    justification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    proposed_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    proposed_system_prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    proposed_rank: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=HiringRequestStatus.OPEN.value, index=True
    )
    approved_employee_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("employees.id"), nullable=True, index=True
    )
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    company = relationship("Company", backref="hiring_requests")
    requested_by = relationship("Employee", foreign_keys=[requested_by_employee_id], backref="hiring_requests_requested")
    department = relationship("Department", backref="hiring_requests")
    approved_employee = relationship("Employee", foreign_keys=[approved_employee_id], backref="hiring_requests_approved")
    created_by = relationship("User", backref="created_hiring_requests")