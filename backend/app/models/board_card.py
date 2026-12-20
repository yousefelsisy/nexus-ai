import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class BoardType(str, Enum):
    TASKS = "tasks"
    MEMORY = "memory"
    HR = "hr"


class BoardCard(Base):
    __tablename__ = "board_cards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    board: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # tasks/memory/hr
    column: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    task_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("tasks.id"), nullable=True, index=True)
    memory_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("memories.id"), nullable=True, index=True)
    employee_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    company = relationship("Company", backref="board_cards")
    task = relationship("Task", backref="board_cards")
    memory = relationship("Memory", backref="board_cards")
    employee = relationship("Employee", backref="board_cards")
    created_by = relationship("User", backref="created_board_cards")