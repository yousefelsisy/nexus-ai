import json
from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import and_, select

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    require_company_role,
)
from app.db import User
from app.errors import (
    NotFoundError,
    ValidationError,
)
from app.models.board_card import BoardCard, BoardType
from app.models.company import Company
from app.models.employee import Employee
from app.models.memory import Memory, MemoryScope
from app.models.task import Task, TaskStatus
from app.text_validation import OptionalMultilineText, clean_display_name, clean_optional_display_name

logger = structlog.get_logger()

router = APIRouter(prefix="/boards", tags=["boards"])


# --- Pydantic Models ---


class BoardCardCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    board: str  # tasks/memory (hr tab renders hiring requests, not cards)
    column: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    body: OptionalMultilineText = Field(default=None, max_length=20_000)
    task_id: str | None = None
    memory_id: str | None = None
    employee_id: str | None = None
    position: StrictInt = Field(default=0, ge=0, le=1_000_000)

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        return clean_display_name(v, "Title")

    @field_validator("board")
    @classmethod
    def validate_board(cls, v: str) -> str:
        # board="hr" used to be accepted, but no board endpoint or
        # column set renders hr cards (the HR tab shows hiring
        # requests), so the card was created and silently invisible
        # everywhere (mega sweep 2026-12-31, backend cycle D).
        if v not in [BoardType.TASKS.value, BoardType.MEMORY.value]:
            raise ValueError("Board must be one of: tasks, memory")
        return v


class BoardCardUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    column: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    body: OptionalMultilineText = Field(default=None, max_length=20_000)
    position: StrictInt | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str | None) -> str | None:
        return clean_optional_display_name(v, "Title")


class BoardCardPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    board: str
    column: str
    title: str
    body: str | None = None
    task_id: str | None = None
    memory_id: str | None = None
    employee_id: str | None = None
    position: int
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class TaskBoardColumn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    column: str
    title: str
    cards: list[BoardCardPublic]


class TaskBoardResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    columns: list[TaskBoardColumn]


# Task status to column mapping
TASK_STATUS_TO_COLUMN = {
    TaskStatus.DRAFT.value: "planned",
    TaskStatus.QUEUED.value: "planned",
    TaskStatus.RUNNING.value: "in_progress",
    TaskStatus.WAITING_FOR_APPROVAL.value: "in_progress",
    TaskStatus.WAITING_FOR_INPUT.value: "in_progress",
    TaskStatus.BLOCKED.value: "in_progress",
    TaskStatus.COMPLETED.value: "done",
    TaskStatus.FAILED.value: "done",
    TaskStatus.CANCELLED.value: "done",
}

COLUMN_ORDER = ["planned", "in_progress", "done"]
BOARD_COLUMNS = {
    BoardType.TASKS.value: set(COLUMN_ORDER),
    BoardType.MEMORY.value: {"company", "employee", "task", "user"},
}
COLUMN_TITLES = {
    "planned": "Planned",
    "in_progress": "In Progress",
    "done": "Done",
}


# --- Helper Functions ---


async def get_board_card_in_company(card_id: str, company_id: str) -> BoardCard | None:
    async with db.async_session_factory() as session:
        stmt = select(BoardCard).where(BoardCard.id == card_id, BoardCard.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


# --- Endpoints ---


@router.get("/{company_id}/tasks", response_model=TaskBoardResponse)
async def get_task_board(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """Get task board with real tasks grouped into columns + manual cards. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")

        # Get all tasks for this company
        task_stmt = select(Task).where(Task.company_id == company_id)
        task_result = await session.execute(task_stmt)
        tasks = task_result.scalars().all()

        # Get manual board cards for tasks board
        card_stmt = (
            select(BoardCard)
            .where(BoardCard.company_id == company_id, BoardCard.board == BoardType.TASKS.value)
            .order_by(BoardCard.position)
        )
        card_result = await session.execute(card_stmt)
        manual_cards = card_result.scalars().all()

        # Group tasks by column
        columns = {col: [] for col in COLUMN_ORDER}

        # Add real tasks
        for task in tasks:
            column = TASK_STATUS_TO_COLUMN.get(task.status, "planned")
            # Create a board card representation for the task
            task_card = BoardCardPublic(
                id=f"task_{task.id}",
                company_id=company_id,
                board=BoardType.TASKS.value,
                column=column,
                title=task.title,
                body=task.prompt,
                task_id=task.id,
                memory_id=None,
                employee_id=task.employee_id,
                position=0,
                created_by_user_id="",
                created_at=task.created_at,
                updated_at=task.updated_at,
            )
            columns[column].append(task_card)

        # Add manual cards
        for card in manual_cards:
            if card.column in columns:
                columns[card.column].append(BoardCardPublic.model_validate(card))

        # Sort by position
        for col in columns:
            columns[col].sort(key=lambda c: c.position)

        # Build response
        board_columns = []
        for col in COLUMN_ORDER:
            board_columns.append(
                TaskBoardColumn(
                    column=col,
                    title=COLUMN_TITLES[col],
                    cards=columns[col],
                )
            )

        return TaskBoardResponse(columns=board_columns)


@router.post("/{company_id}/cards", response_model=BoardCardPublic, status_code=status.HTTP_201_CREATED)
async def create_board_card(
    company_id: str,
    card_in: BoardCardCreate,
    user: User = Depends(get_current_user),
):
    """Create a manual board card. Requires member+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        # A card in an unknown column is invisible on its board.
        _known = BOARD_COLUMNS.get(card_in.board)
        if _known is not None and card_in.column not in _known:
            raise ValidationError(
                f"Column must be one of: {', '.join(sorted(_known))}"
            )
        # A card's link must match its board: a memory-board card
        # carrying task_id (or tasks-board carrying memory_id) was
        # stored with a link no board renders or follows, the same
        # invisible-card class as board="hr" (sweep 2026-12-31 06:54).
        if card_in.board == BoardType.MEMORY.value and card_in.task_id:
            raise ValidationError("Memory board cards cannot link a task")
        if card_in.board == BoardType.TASKS.value and card_in.memory_id:
            raise ValidationError("Tasks board cards cannot link a memory")
        # Validate references
        if card_in.task_id:
            task = await session.get(Task, card_in.task_id)
            if not task or task.company_id != company_id:
                raise NotFoundError("Task not found in this company")

        if card_in.memory_id:
            memory = await session.get(Memory, card_in.memory_id)
            if not memory or memory.company_id != company_id:
                raise NotFoundError("Memory not found in this company")

        if card_in.employee_id:
            employee = await session.get(Employee, card_in.employee_id)
            if not employee or employee.company_id != company_id:
                raise NotFoundError("Employee not found in this company")

        card = BoardCard(
            company_id=company_id,
            board=card_in.board,
            column=card_in.column,
            title=card_in.title,
            body=card_in.body,
            task_id=card_in.task_id,
            memory_id=card_in.memory_id,
            employee_id=card_in.employee_id,
            position=card_in.position,
            created_by_user_id=user.id,
        )
        session.add(card)
        await session.commit()
        await session.refresh(card)

    logger.info("board_card_created", card_id=card.id, company_id=company_id, user_id=user.id)
    return BoardCardPublic.model_validate(card)


@router.patch("/{company_id}/cards/{card_id}", response_model=BoardCardPublic)
async def update_board_card(
    company_id: str,
    card_id: str,
    card_in: BoardCardUpdate,
    user: User = Depends(get_current_user),
):
    """Update a manual board card. Requires member+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        card = await get_board_card_in_company(card_id, company_id)
        if not card:
            raise NotFoundError("Board card not found")

        # Every row in board_cards is a manual card (task-generated
        # board entries are synthetic "task_<id>" ids that never reach
        # this lookup), so a manual card that merely LINKS a task must
        # stay editable — blocking it made such cards permanent.
        if card_in.column is not None:
            _known = BOARD_COLUMNS.get(card.board)
            if _known is None:
                # Legacy hr card: no column set renders it; moving it
                # would keep it invisible. Delete still works.
                raise ValidationError(
                    "This card is on a board that no longer exists; delete it instead"
                )
            if card_in.column not in _known:
                raise ValidationError(
                    f"Column must be one of: {', '.join(sorted(_known))}"
                )
            card.column = card_in.column
        if card_in.title is not None:
            card.title = card_in.title
        if "body" in card_in.model_fields_set:
            card.body = card_in.body
        if card_in.position is not None:
            card.position = card_in.position

        session.add(card)
        await session.commit()
        await session.refresh(card)

    logger.info("board_card_updated", card_id=card.id, user_id=user.id)
    return BoardCardPublic.model_validate(card)


@router.delete("/{company_id}/cards/{card_id}")
async def delete_board_card(
    company_id: str,
    card_id: str,
    user: User = Depends(get_current_user),
):
    """Delete a manual board card. Requires member+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        card = await get_board_card_in_company(card_id, company_id)
        if not card:
            raise NotFoundError("Board card not found")

        # Manual card (see update): a linked task does not make it
        # task-generated; deleting the card never touches the task.
        from sqlalchemy import delete

        stmt = delete(BoardCard).where(BoardCard.id == card_id)
        result = await session.execute(stmt)
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Board card not found")
        await session.commit()

    logger.info("board_card_deleted", card_id=card_id, user_id=user.id)
    return {"message": "Board card deleted"}


@router.get("/{company_id}/memory", response_model=list[BoardCardPublic])
async def get_memory_board(
    company_id: str,
    employee_id: str | None = Query(None, description="Filter memories by employee's memory_scopes"),
    user: User = Depends(get_current_user),
):
    """Get memory board. With employee_id, filter by that employee's memory_scopes + own employee scope. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")

        employee = None
        if employee_id:
            stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
            employee = (await session.execute(stmt)).scalar_one_or_none()
            if not employee:
                raise NotFoundError("Employee not found in this company")

        # Get manual memory board cards
        card_stmt = (
            select(BoardCard)
            .where(BoardCard.company_id == company_id, BoardCard.board == BoardType.MEMORY.value)
            .order_by(BoardCard.position)
        )
        card_result = await session.execute(card_stmt)
        manual_cards = card_result.scalars().all()

        # If no employee filter, return all company memories + manual cards
        if not employee:
            # Get all company-scope memories
            mem_stmt = select(Memory).where(Memory.company_id == company_id, Memory.scope == MemoryScope.COMPANY.value)
            mem_result = await session.execute(mem_stmt)
            company_memories = mem_result.scalars().all()

            cards = [BoardCardPublic.model_validate(c) for c in manual_cards]
            for mem in company_memories:
                cards.append(
                    BoardCardPublic(
                        id=f"memory_{mem.id}",
                        company_id=company_id,
                        board=BoardType.MEMORY.value,
                        column="company",
                        title=mem.title,
                        body=mem.content,
                        task_id=None,
                        memory_id=mem.id,
                        employee_id=None,
                        position=0,
                        created_by_user_id=mem.owner_user_id or "",
                        created_at=mem.created_at,
                        updated_at=mem.updated_at,
                    )
                )
            return cards

        # Filter memories by employee's memory_scopes
        try:
            memory_scopes = json.loads(employee.memory_scopes)
        except json.JSONDecodeError:
            memory_scopes = ["company", "employee", "task"]

        # Always include employee's own employee scope
        if "employee" not in memory_scopes:
            memory_scopes.append("employee")

        # Build query based on scopes
        scope_conditions = []
        if "company" in memory_scopes:
            scope_conditions.append(and_(Memory.scope == MemoryScope.COMPANY.value, Memory.company_id == company_id))
        if "employee" in memory_scopes:
            scope_conditions.append(and_(Memory.scope == MemoryScope.EMPLOYEE.value, Memory.employee_id == employee.id))
        if "task" in memory_scopes:
            scope_conditions.append(and_(Memory.scope == MemoryScope.TASK.value, Memory.company_id == company_id))
        if "user" in memory_scopes:
            scope_conditions.append(and_(Memory.scope == MemoryScope.USER.value, Memory.owner_user_id == user.id))

        if not scope_conditions:
            # No valid scopes, return empty
            return [BoardCardPublic.model_validate(c) for c in manual_cards]

        from sqlalchemy import or_

        mem_stmt = select(Memory).where(or_(*scope_conditions))
        mem_result = await session.execute(mem_stmt)
        filtered_memories = mem_result.scalars().all()

        # Combine with manual cards
        cards = [BoardCardPublic.model_validate(c) for c in manual_cards]
        for mem in filtered_memories:
            # Determine column based on scope
            column = mem.scope
            if column not in ["company", "employee", "task", "user"]:
                column = "company"
            cards.append(
                BoardCardPublic(
                    id=f"memory_{mem.id}",
                    company_id=company_id,
                    board=BoardType.MEMORY.value,
                    column=column,
                    title=mem.title,
                    body=mem.content,
                    task_id=None,
                    memory_id=mem.id,
                    employee_id=mem.employee_id,
                    position=0,
                    created_by_user_id=mem.owner_user_id or "",
                    created_at=mem.created_at,
                    updated_at=mem.updated_at,
                )
            )

        # Sort: pinned first, then by updated_at descending
        cards.sort(key=lambda c: (not getattr(c, "pinned", False), -(c.updated_at.timestamp() if c.updated_at else 0)))

        return cards
