import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class McpServer(Base):
    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    transport: Mapped[str] = mapped_column(String(20), nullable=False)  # "stdio" or "http"
    command: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    args: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array
    url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    secret_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=None, default=lambda: datetime.now().replace(tzinfo=None), nullable=False)

    # Per-employee MCP fields (nullable=company-wide legacy, set when linked to employee)
    employee_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True, index=True)
    discovered_tools: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array of tool schemas
    health_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    company = relationship("Company", backref="mcp_servers")
    owner = relationship("User", backref="mcp_servers")
    employee = relationship("Employee", backref="mcp_servers_linked")