from app.db import Base

# Import all models to register with Base
from app.models.company import Company, CompanyStatus
from app.models.provider_connection import ProviderConnection, ProviderConnectionStatus
from app.models.employee import (
    Employee,
    EmployeeStatus,
    EmployeeRank,
    EmployeeTaskScope,
)
from app.models.task import Task, TaskStatus
from app.models.approval_request import ApprovalRequest, ApprovalStatus, ApprovalType
from app.models.tool_grant import ToolGrant
from app.models.mcp_server import McpServer
from app.models.tool_execution import ToolExecution
from app.models.memory import Memory, MemoryScope, MemorySource
from app.models.office_layout import OfficeLayout
from app.models.membership import (
    CompanyMembership,
    CompanyInvite,
    MembershipEvent,
    CompanyRole,
)
from app.models.department import Department
from app.models.board_card import BoardCard, BoardType
from app.models.hiring_request import HiringRequest, HiringRequestStatus
from app.models.proposal import Proposal, ProposalStatus
from app.models.chat import ChatThread, ChatMessage
from app.models.agent_action_log import AgentActionLog
from app.models.skill import Skill, EmployeeSkill, SkillUsage, SkillVettingStatus, SkillSource

__all__ = [
    "Base",
    "Company",
    "CompanyStatus",
    "ProviderConnection",
    "ProviderConnectionStatus",
    "Employee",
    "EmployeeStatus",
    "EmployeeRank",
    "EmployeeTaskScope",
    "Task",
    "TaskStatus",
    "ApprovalRequest",
    "ApprovalStatus",
    "ApprovalType",
    "ToolGrant",
    "McpServer",
    "ToolExecution",
    "Memory",
    "MemoryScope",
    "MemorySource",
    "OfficeLayout",
    "CompanyMembership",
    "CompanyInvite",
    "MembershipEvent",
    "CompanyRole",
    "Department",
    "BoardCard",
    "BoardType",
    "HiringRequest",
    "HiringRequestStatus",
    "Proposal",
    "ProposalStatus",
    "ChatThread",
    "ChatMessage",
    "AgentActionLog",
    "Skill",
    "EmployeeSkill",
    "SkillUsage",
    "SkillVettingStatus",
    "SkillSource",
]