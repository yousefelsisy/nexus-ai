"""Skills library + per-employee assignment API."""

import json
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app import db
from app.auth import get_current_user
from app.collab.permissions import CompanyRole, require_company_role
from app.db import User
from app.errors import NotFoundError, ValidationError
from app.models.employee import Employee
from app.models.skill import EmployeeSkill, Skill, SkillUsage
from app.skills.service import extract_zip_skill, github_raw_candidates, parse_skill_md, seed_builtins, slugify
from app.skills.vetting import vet_skill

router = APIRouter(prefix="/skills", tags=["skills"])


class SkillPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    company_id: str | None = None
    name: str
    display_name: str | None = None
    description: str | None = None
    instructions: str | None = None
    source: str
    source_url: str | None = None
    version: str
    vetting_status: str
    vetting_report: str | None = None
    enabled: bool
    is_builtin: bool
    created_at: datetime
    updated_at: datetime


class SkillCreate(BaseModel):
    company_id: str
    name: str = Field(min_length=1)
    display_name: str | None = None
    description: str | None = None
    instructions: str = Field(min_length=1)


class SkillImport(BaseModel):
    company_id: str
    kind: str = "markdown"
    content: str | None = None
    url: str | None = None


class SkillPatch(BaseModel):
    enabled: bool | None = None
    display_name: str | None = None
    description: str | None = None
    instructions: str | None = None


class AssignIn(BaseModel):
    company_id: str
    skill_id: str


class EmployeeSkillPublic(BaseModel):
    id: str
    employee_id: str
    skill_id: str
    enabled: bool
    skill: SkillPublic


async def _make(session, user, company_id, name, display, desc, instr, source, url=None, extra_text=""):
    report = vet_skill(" ".join([name or "", display or "", desc or "", instr or "", extra_text]))
    if report["status"] == "blocked":
        raise ValidationError(f"Skill blocked by vetting: {[f['rule'] for f in report['findings']]}")
    slug = slugify(name)
    ex = (
        await session.execute(select(Skill).where(Skill.company_id == company_id, Skill.name == slug))
    ).scalar_one_or_none()
    if ex:
        raise ValidationError("Skill with this name already exists in company")
    s = Skill(
        company_id=company_id,
        owner_user_id=user.id,
        name=slug,
        display_name=display or name,
        description=desc,
        instructions=instr,
        source=source,
        source_url=url,
        version="1.0.0",
        vetting_status=report["status"],
        vetting_report=json.dumps(report),
        # Warning-flagged imports stay disabled until an admin reviews
        # the full text and explicitly enables them.
        enabled=report["status"] == "ok",
        is_builtin=False,
    )
    session.add(s)
    await session.commit()
    await session.refresh(s)
    return s


@router.get("", response_model=list[SkillPublic])
async def list_skills(company_id: str = Query(...), user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        await seed_builtins(session)
        rows = (
            (
                await session.execute(
                    select(Skill)
                    .where(or_(Skill.company_id == company_id, Skill.is_builtin == True))
                    .order_by(Skill.is_builtin.desc(), Skill.name)
                )
            )
            .scalars()
            .all()
        )
        return [SkillPublic.model_validate(s) for s in rows]


@router.post("", response_model=SkillPublic, status_code=status.HTTP_201_CREATED)
async def create_skill(body: SkillCreate, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, body.company_id, user, CompanyRole.ADMIN)
        return SkillPublic.model_validate(
            await _make(
                session,
                user,
                body.company_id,
                body.name,
                body.display_name,
                body.description,
                body.instructions,
                "manual",
            )
        )


@router.post("/import", response_model=SkillPublic, status_code=status.HTTP_201_CREATED)
async def import_skill(body: SkillImport, user: User = Depends(get_current_user)):
    # Authorize BEFORE any outbound fetch.
    async with db.async_session_factory() as _auth_session:
        await require_company_role(_auth_session, body.company_id, user, CompanyRole.ADMIN)
    text = body.content or ""
    source = "markdown"
    if body.kind == "github":
        url = body.url or ""
        if not (url.startswith("https://github.com/") or url.startswith("https://raw.githubusercontent.com/")):
            raise ValidationError("Only github.com / raw.githubusercontent.com URLs allowed")
        candidates = github_raw_candidates(url)
        if not candidates:
            raise ValidationError("Only github.com / raw.githubusercontent.com URLs allowed")
        text = None
        last_status = None
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=20, follow_redirects=False) as c:
                for raw in candidates:
                    async with c.stream("GET", raw) as r:
                        last_status = r.status_code
                        if r.status_code != 200:
                            continue
                        chunks, total = [], 0
                        async for chunk in r.aiter_bytes():
                            total += len(chunk)
                            if total > 1_000_000:
                                raise ValidationError("SKILL.md too large (max 1MB)")
                            chunks.append(chunk)
                        text = b"".join(chunks).decode("utf-8", "replace")
                        break
        except httpx.HTTPError as exc:
            raise ValidationError(f"Could not fetch SKILL.md: {exc}") from None
        if text is None:
            raise ValidationError(
                f"Could not fetch SKILL.md ({last_status}); paste a direct SKILL.md or folder URL"
            )
        source = "github"
    slug, display, desc, instr = parse_skill_md(text)
    async with db.async_session_factory() as session:
        await require_company_role(session, body.company_id, user, CompanyRole.ADMIN)
        return SkillPublic.model_validate(
            await _make(session, user, body.company_id, slug, display, desc, instr, source, body.url)
        )


@router.post("/import-zip", response_model=SkillPublic, status_code=status.HTTP_201_CREATED)
async def import_zip(
    company_id: str = Query(...), file: UploadFile = File(...), user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as _s:
        await require_company_role(_s, company_id, user, CompanyRole.ADMIN)
    data = await file.read(5_000_001)
    if len(data) > 5_000_000:
        raise ValidationError("Skill ZIP too large (max 5MB)")
    try:
        text, extra = extract_zip_skill(data)
    except Exception as e:
        raise ValidationError(str(e)) from None
    slug, display, desc, instr = parse_skill_md(text)
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        return SkillPublic.model_validate(
            await _make(session, user, company_id, slug, display, desc, instr, "zip", None, extra)
        )


@router.patch("/{skill_id}", response_model=SkillPublic)
async def patch_skill(
    skill_id: str, body: SkillPatch, company_id: str = Query(...), user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        s = await session.get(Skill, skill_id)
        if not s or (s.company_id not in (company_id, None)):
            raise NotFoundError("Skill not found")
        if s.is_builtin:
            raise ValidationError("Builtin skills are read-only")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(s, k, v)
        if body.instructions is not None:
            rep = vet_skill(body.instructions)
            if rep["status"] == "blocked":
                raise ValidationError("Skill blocked by vetting")
            s.vetting_status = rep["status"]
            s.vetting_report = json.dumps(rep)
        await session.commit()
        await session.refresh(s)
        return SkillPublic.model_validate(s)


@router.delete("/{skill_id}")
async def delete_skill(skill_id: str, company_id: str = Query(...), user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        s = await session.get(Skill, skill_id)
        if not s or s.company_id != company_id:
            raise NotFoundError("Skill not found")
        if s.is_builtin:
            raise ValidationError("Cannot delete builtin skill")
        for es in (
            (await session.execute(select(EmployeeSkill).where(EmployeeSkill.skill_id == skill_id))).scalars().all()
        ):
            await session.delete(es)
        await session.delete(s)
        await session.commit()
        return {"message": "deleted"}


async def _employee(session, employee_id, company_id):
    e = await session.get(Employee, employee_id)
    if not e or e.company_id != company_id:
        raise NotFoundError("Employee not found")
    return e


@router.get("/employees/{employee_id}", response_model=list[EmployeeSkillPublic])
async def list_employee_skills(employee_id: str, company_id: str = Query(...), user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        await _employee(session, employee_id, company_id)
        rows = (
            await session.execute(
                select(EmployeeSkill, Skill)
                .join(Skill, Skill.id == EmployeeSkill.skill_id)
                .where(EmployeeSkill.employee_id == employee_id)
            )
        ).all()
        return [
            EmployeeSkillPublic(
                id=es.id,
                employee_id=es.employee_id,
                skill_id=es.skill_id,
                enabled=es.enabled,
                skill=SkillPublic.model_validate(s),
            )
            for es, s in rows
        ]


@router.post("/employees/{employee_id}", response_model=EmployeeSkillPublic, status_code=status.HTTP_201_CREATED)
async def assign_skill(employee_id: str, body: AssignIn, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, body.company_id, user, CompanyRole.ADMIN)
        await _employee(session, employee_id, body.company_id)
        s = await session.get(Skill, body.skill_id)
        if not s or (s.company_id not in (body.company_id, None)):
            raise NotFoundError("Skill not found")
        if s.vetting_status == "blocked":
            raise ValidationError("Blocked skill cannot be assigned")
        ex = (
            await session.execute(
                select(EmployeeSkill).where(
                    EmployeeSkill.employee_id == employee_id, EmployeeSkill.skill_id == body.skill_id
                )
            )
        ).scalar_one_or_none()
        if ex:
            raise ValidationError("Skill already assigned")
        es = EmployeeSkill(employee_id=employee_id, skill_id=body.skill_id, company_id=body.company_id, enabled=True)
        session.add(es)
        await session.commit()
        await session.refresh(es)
        return EmployeeSkillPublic(
            id=es.id,
            employee_id=es.employee_id,
            skill_id=es.skill_id,
            enabled=es.enabled,
            skill=SkillPublic.model_validate(s),
        )


@router.patch("/employees/{employee_id}/{skill_id}")
async def toggle_employee_skill(
    employee_id: str,
    skill_id: str,
    body: SkillPatch,
    company_id: str = Query(...),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        es = (
            await session.execute(
                select(EmployeeSkill).where(
                    EmployeeSkill.employee_id == employee_id,
                    EmployeeSkill.skill_id == skill_id,
                    EmployeeSkill.company_id == company_id,
                )
            )
        ).scalar_one_or_none()
        if not es:
            raise NotFoundError("Assignment not found")
        if body.enabled is not None:
            es.enabled = body.enabled
        await session.commit()
        return {"enabled": es.enabled}


@router.delete("/employees/{employee_id}/{skill_id}")
async def unassign_skill(
    employee_id: str, skill_id: str, company_id: str = Query(...), user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        es = (
            await session.execute(
                select(EmployeeSkill).where(
                    EmployeeSkill.employee_id == employee_id,
                    EmployeeSkill.skill_id == skill_id,
                    EmployeeSkill.company_id == company_id,
                )
            )
        ).scalar_one_or_none()
        if not es:
            raise NotFoundError("Assignment not found")
        await session.delete(es)
        await session.commit()
        return {"message": "unassigned"}


@router.get("/usage")
async def skill_usage(
    employee_id: str = Query(...), company_id: str = Query(...), user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        await _employee(session, employee_id, company_id)
        rows = (
            (
                await session.execute(
                    select(SkillUsage)
                    .where(SkillUsage.employee_id == employee_id)
                    .order_by(SkillUsage.created_at.desc())
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": r.id,
                "skill_id": r.skill_id,
                "task_id": r.task_id,
                "context": r.context,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
