import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("companies.id"), nullable=True, index=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False)  # "builtin", "manual", "folder", "zip", "github"
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False, default="1.0.0")
    vetting_status: Mapped[str] = mapped_column(String(20), nullable=False, default="ok")  # "ok", "warning", "blocked"
    vetting_report: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=None, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=None, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_skills_company_name"),
    )

    company = relationship("Company", backref="skills")
    owner = relationship("User", backref="owned_skills")
    employees: Mapped[list["EmployeeSkill"]] = relationship("EmployeeSkill", back_populates="skill")


class SkillVettingStatus:
    OK = "ok"
    WARNING = "warning"
    BLOCKED = "blocked"


class SkillSource:
    BUILTIN = "builtin"
    MANUAL = "manual"
    FOLDER = "folder"
    ZIP = "zip"
    GITHUB = "github"


class EmployeeSkill(Base):
    __tablename__ = "employee_skills"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    skill_id: Mapped[str] = mapped_column(String(36), ForeignKey("skills.id"), nullable=False)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    assigned_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=None, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )

    __table_args__ = (UniqueConstraint("employee_id", "skill_id", name="uq_employee_skill"),)

    employee = relationship("Employee", foreign_keys=[employee_id], backref="employee_skills")
    skill = relationship("Skill", back_populates="employees")
    company = relationship("Company", backref="employee_skills")

    @property
    def unique_key(self) -> tuple:
        return (self.employee_id, self.skill_id)


class SkillUsage(Base):
    __tablename__ = "skill_usages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    skill_id: Mapped[str] = mapped_column(String(36), ForeignKey("skills.id"), nullable=False)
    task_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("tasks.id"), nullable=True, index=True)
    context: Mapped[str] = mapped_column(String(20), nullable=False)  # "task", "chat"
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=None, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )

    employee = relationship("Employee", backref="skill_usages")
    skill = relationship("Skill")
    task = relationship("Task")
