import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class ProposalStatus(str):
    PENDING = "pending"
    FORWARD = "forwarded"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"


class Proposal(Base):
    __tablename__ = "proposals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    from_employee_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("employees.id"), nullable=True, index=True
    )
    current_reviewer_employee_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("employees.id"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ProposalStatus.PENDING, index=True)
    history: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    company = relationship("Company", backref="proposals")
    from_employee = relationship("Employee", foreign_keys=[from_employee_id], backref="proposed_proposals")
    current_reviewer = relationship(
        "Employee", foreign_keys=[current_reviewer_employee_id], backref="reviewing_proposals"
    )
