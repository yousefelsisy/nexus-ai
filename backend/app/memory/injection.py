"""Memory Injection: Gather accessible memories for task execution and build context block."""

import json

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.memory.service import MemoryService
from app.models.company import Company
from app.models.employee import Employee
from app.models.memory import Memory, MemoryScope
from app.models.task import Task

logger = structlog.get_logger()


async def gather_accessible_memories(
    session: AsyncSession,
    task: Task,
    employee: Employee,
    company: Company,
    user_id: str,
) -> list[Memory]:
    """
    Gather all memories accessible to a task execution, respecting employee.memory_scopes:
    - Task scope memories for this task (if "task" in employee.memory_scopes)
    - Employee scope memories for this employee (if "employee" in employee.memory_scopes)
    - Company scope memories for this company (if "company" in employee.memory_scopes)
    - User scope memories for the user (if "user" in employee.memory_scopes)
    """
    memories = []

    # Parse employee's memory scopes
    try:
        employee_scopes = json.loads(employee.memory_scopes)
    except (json.JSONDecodeError, TypeError):
        employee_scopes = ["company", "employee", "task"]

    # 1. Task scope memories for this task
    if "task" in employee_scopes and task is not None:
        task_memories = await MemoryService.list_memories(
            session,
            user_id=user_id,
            scope=MemoryScope.TASK.value,
            task_id=task.id if task else None,
            include_archived=False,
        )
        memories.extend(task_memories)

    # 2. Employee scope memories for this employee
    if "employee" in employee_scopes:
        employee_memories = await MemoryService.list_memories(
            session,
            user_id=user_id,
            scope=MemoryScope.EMPLOYEE.value,
            employee_id=employee.id,
            include_archived=False,
        )
        memories.extend(employee_memories)

    # 3. Company scope memories for this company
    if "company" in employee_scopes:
        company_memories = await MemoryService.list_memories(
            session,
            user_id=user_id,
            scope=MemoryScope.COMPANY.value,
            company_id=company.id,
            include_archived=False,
        )
        memories.extend(company_memories)

    # 4. User scope memories for the user
    if "user" in employee_scopes:
        user_memories = await MemoryService.list_memories(
            session,
            user_id=user_id,
            scope=MemoryScope.USER.value,
            include_archived=False,
        )
        memories.extend(user_memories)

    return memories


def estimate_chars(text: str) -> int:
    """Estimate character count (rough token estimate * 4)."""
    return len(text)


def format_memory_block(memories: list[Memory], char_budget: int, prompt: str = "") -> tuple[str, list[str]]:
    """
    Format memories into a context block respecting character budget.
    Priority: pinned first, then by relevance (we'll use recency as proxy), then recency.
    Returns (formatted_block, injected_memory_ids)
    """
    if not memories:
        return "", []

    # Sort: pinned first (pinned=True comes first), then by updated_at descending (most recent first)
    # Use negative timestamp for descending order, pinned sorts naturally (False < True)
    prompt_words = {w.strip("؟?.,،:؛!") for w in prompt.split() if len(w) > 2}

    def sort_key(m: Memory):
        dt = m.updated_at or m.created_at
        ts = dt.timestamp() if dt else 0
        text = f"{m.title} {m.content}"
        relevance = sum(1 for w in prompt_words if w in text)
        return (not m.pinned, -relevance, -ts)

    sorted_memories = sorted(memories, key=sort_key)

    # Build context block
    blocks = []
    injected_ids = []
    current_chars = 0

    # Header
    header = (
        "=== Company and employee memory (confirmed facts) ===\n"
        "The following memories are authoritative facts. Use their exact "
        "numbers, prices and policies verbatim; never guess or substitute.\n"
    )
    current_chars += len(header)

    for memory in sorted_memories:
        # Format each memory
        pin_marker = " 📌" if memory.pinned else ""
        scope_label = f"[{memory.scope.upper()}]"

        memory_text = f"{scope_label} {memory.title}{pin_marker}\n{memory.content}\n---\n"
        memory_chars = len(memory_text)

        if current_chars + memory_chars > char_budget:
            # Skip this one and try smaller memories; if nothing has
            # been injected yet, truncate this memory to fit so a
            # single oversize pinned fact still reaches the prompt.
            remaining = char_budget - current_chars
            if not blocks and remaining > 200:
                memory_text = memory_text[: remaining - 10] + "\n---\n"
                blocks.append(memory_text)
                injected_ids.append(memory.id)
                current_chars += len(memory_text)
            logger.info(
                "memory_injection_budget_exceeded",
                budget=char_budget,
                used=current_chars,
                remaining=char_budget - current_chars,
            )
            continue

        blocks.append(memory_text)
        injected_ids.append(memory.id)
        current_chars += memory_chars

    # Add footer
    footer = "=== End of memory ===\n"
    if current_chars + len(footer) <= char_budget:
        blocks.append(footer)

    context_block = header + "".join(blocks)
    return context_block, injected_ids


async def inject_memory_into_task(
    session: AsyncSession,
    task: Task,
    employee: Employee,
    company: Company,
    user_id: str,
    prompt: str,
) -> tuple[str, list[str]]:
    """
    Inject relevant memories into the task prompt, respecting employee.memory_scopes.
    Returns (updated_prompt, injected_memory_ids)
    """
    if not settings.MEMORY_INJECTION_ENABLED:
        return prompt, []

    # Gather accessible memories (now respects employee.memory_scopes)
    memories = await gather_accessible_memories(session, task, employee, company, user_id)

    if not memories:
        return prompt, []

    # Get char budget from config
    char_budget = settings.MEMORY_INJECTION_CHAR_BUDGET

    # Format memory block
    memory_block, injected_ids = format_memory_block(memories, char_budget, prompt)

    if not memory_block or not injected_ids:
        return prompt, []

    # Prepend memory context to prompt
    updated_prompt = memory_block + "\n\n" + prompt

    logger.info(
        "memory_injected", task_id=task.id if task else None, injected_count=len(injected_ids), char_budget=char_budget
    )

    return updated_prompt, injected_ids


async def store_injected_memory_ids(
    session: AsyncSession,
    task_id: str,
    memory_ids: list[str],
) -> None:
    """Store injected memory IDs on the task."""
    stmt = select(Task).where(Task.id == task_id)
    result = await session.execute(stmt)
    task = result.scalar_one_or_none()

    if task:
        task.injected_memory_ids = json.dumps(memory_ids)
        session.add(task)
        await session.flush()
