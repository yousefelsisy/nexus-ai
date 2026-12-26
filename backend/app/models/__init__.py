from app.db import Base
from app.features7.models import (
    Meeting,
    Notification,
    PushSubscription,
    Simulation,
    VisualMemory,
    WorkSchedule,
)
from app.models.agent_action_log import AgentActionLog
from app.models.approval_request import ApprovalRequest, ApprovalStatus, ApprovalType
from app.models.board_card import BoardCard, BoardType
from app.models.chat import ChatMessage, ChatThread

# Import all models to register with Base
from app.models.company import Company, CompanyStatus
from app.models.department import Department
from app.models.employee import (
    Employee,
    EmployeeRank,
    EmployeeStatus,
    EmployeeTaskScope,
)
from app.models.hiring_request import HiringRequest, HiringRequestStatus
from app.models.mcp_server import McpServer
from app.models.membership import (
    CompanyInvite,
    CompanyMembership,
    CompanyRole,
    MembershipEvent,
)
from app.models.memory import Memory, MemoryScope, MemorySource
from app.models.office_layout import OfficeLayout
from app.models.project import Project, ProjectStatus
from app.models.proposal import Proposal, ProposalStatus
from app.models.provider_connection import ProviderConnection, ProviderConnectionStatus
from app.models.skill import EmployeeSkill, Skill, SkillSource, SkillUsage, SkillVettingStatus
from app.models.sync_tombstone import SyncTombstone
from app.models.task import Task, TaskStatus
from app.models.tool_execution import ToolExecution
from app.models.tool_grant import ToolGrant

__all__ = [
    "AgentActionLog",
    "ApprovalRequest",
    "ApprovalStatus",
    "ApprovalType",
    "Base",
    "BoardCard",
    "BoardType",
    "ChatMessage",
    "ChatThread",
    "Company",
    "CompanyInvite",
    "CompanyMembership",
    "CompanyRole",
    "CompanyStatus",
    "Department",
    "Employee",
    "EmployeeRank",
    "EmployeeSkill",
    "EmployeeStatus",
    "EmployeeTaskScope",
    "HiringRequest",
    "HiringRequestStatus",
    "McpServer",
    "Meeting",
    "MembershipEvent",
    "Memory",
    "MemoryScope",
    "MemorySource",
    "Notification",
    "OfficeLayout",
    "Project",
    "ProjectStatus",
    "Proposal",
    "ProposalStatus",
    "ProviderConnection",
    "ProviderConnectionStatus",
    "PushSubscription",
    "Simulation",
    "Skill",
    "SkillSource",
    "SkillUsage",
    "SkillVettingStatus",
    "SyncTombstone",
    "Task",
    "TaskStatus",
    "ToolExecution",
    "ToolGrant",
    "VisualMemory",
    "WorkSchedule",
]
