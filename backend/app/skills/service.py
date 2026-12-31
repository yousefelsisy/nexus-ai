"""Skill library: parse/import/seed/assign/inject."""

import io
import json
import re
import zipfile

from sqlalchemy import select

from app.models.skill import EmployeeSkill, Skill, SkillUsage

# One stored-size cap for every creation path (manual, markdown,
# GitHub, ZIP, marketplace): manual create/patch already limited
# instructions to 200k characters, but imports stored up to ~1M, so
# the same skill was legal or illegal depending on the door it came
# through (real-use sweep 2026-12-31 08:36 backend). Transport caps
# (1MB fetch/ZIP entry) stay as download guards; what is STORED is
# capped here.
MAX_SKILL_INSTRUCTIONS = 200_000
MAX_SKILL_DESCRIPTION = 2_000

BUILTINS = [
    (
        "arabic-copywriting",
        "Marketing Copywriting",
        "Clear, persuasive marketing copy for customers",
        "Write in simple, clear language with short sentences. State the price, shipping and cash-on-delivery terms clearly, without exaggeration or unconfirmed promises.",
    ),
    (
        "code-review",
        "Code Review",
        "Review code for bugs, security and performance",
        "Review the code for logic correctness, edge cases, security and permissions, performance, and missing tests. Name the file and line and suggest a specific fix.",
    ),
    (
        "customer-support-ar",
        "Customer Support",
        "Polite, patient replies to customers",
        "Be polite and patient, even with a difficult customer. Collect the name, address, phone number and size before confirming any order, and never promise an unapproved discount.",
    ),
    (
        "research-summary",
        "Research & Summary",
        "Research from trusted sources and summarize with citations",
        "Search official, trusted sources first, never invent numbers, cite the source for every important fact, and separate confirmed facts from uncertain ones.",
    ),
]


def github_raw_candidates(url: str) -> list[str]:
    """Candidate raw.githubusercontent.com URLs for a GitHub skill URL.

    Handles the shapes users actually paste: a direct SKILL.md blob/raw
    URL, a folder (tree) URL, and a bare repo root — the marketplace
    catalog itself lists repo roots. A repo root/folder has no branch in
    the URL, so try the common default branches (main, then master).
    The previous transform produced .../<owner>/<repo>/SKILL.md (no
    branch) for repo roots and kept /tree/ in folder URLs, both 404.
    Returns [] for non-GitHub URLs.
    """
    url = (url or "").strip()
    if url.startswith("https://raw.githubusercontent.com/"):
        raw = url.rstrip("/")
        return [raw if raw.lower().endswith("skill.md") else raw + "/SKILL.md"]
    if not url.startswith("https://github.com/"):
        return []
    path = url[len("https://github.com/") :].strip("/")
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        return []
    owner, repo = parts[0], parts[1].removesuffix(".git")
    rest = parts[2:]
    base = f"https://raw.githubusercontent.com/{owner}/{repo}"
    if rest and rest[0] in ("blob", "tree") and len(rest) >= 2:
        branch, tail = rest[1], rest[2:]
        raw = "/".join([base, branch, *tail]).rstrip("/")
        return [raw if raw.lower().endswith("skill.md") else raw + "/SKILL.md"]
    if rest:  # owner/repo/<folder...> without blob/tree: assume default branch
        tail = "/".join(rest).rstrip("/")
        suffix = "" if tail.lower().endswith("skill.md") else "/SKILL.md"
        return [f"{base}/main/{tail}{suffix}", f"{base}/master/{tail}{suffix}"]
    return [f"{base}/main/SKILL.md", f"{base}/master/SKILL.md"]


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "skill").lower()).strip("-") or "skill"


def parse_skill_md(text):
    name = desc = None
    # A UTF-8 BOM (common from Windows editors) before the frontmatter
    # fence silently dropped the skill's name/description, importing it
    # as a generic "skill" that then collided with the next such import.
    body = (text or "").lstrip("﻿")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", body, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                v = v.strip().strip("\"'")
                if k == "name":
                    name = v
                if k == "description":
                    desc = v
        body = m.group(2)
    if not name:
        h = re.search(r"^#\s+(.+)$", body, re.M)
        name = h.group(1).strip() if h else "skill"
    return slugify(name), name, desc or "", body.strip()


async def seed_builtins(session):
    for slug, display, desc, instr in BUILTINS:
        ex = (
            await session.execute(select(Skill).where(Skill.name == slug, Skill.is_builtin == True))
        ).scalar_one_or_none()
        if ex:
            # Keep builtins in the current (English) wording on upgraded
            # installs too; user-created skills are never touched.
            ex.display_name, ex.description, ex.instructions = display, desc, instr
        else:
            session.add(
                Skill(
                    name=slug,
                    display_name=display,
                    description=desc,
                    instructions=instr,
                    source="builtin",
                    version="1.0.0",
                    vetting_status="ok",
                    vetting_report=json.dumps({"status": "ok", "findings": []}),
                    enabled=True,
                    is_builtin=True,
                )
            )
    await session.commit()


async def employee_skills(session, employee_id):
    rows = (
        await session.execute(
            select(EmployeeSkill, Skill)
            .join(Skill, Skill.id == EmployeeSkill.skill_id)
            .where(EmployeeSkill.employee_id == employee_id)
        )
    ).all()
    return rows


async def build_skill_context(session, employee_id, query, context="task", task_id=None):
    rows = await employee_skills(session, employee_id)
    active = [(es, s) for es, s in rows if es.enabled and s.enabled and s.vetting_status != "blocked"]
    if not active:
        return ""
    q = set(re.findall(r"[\w\u0600-\u06FF]+", (query or "").lower()))

    def relevant(s):
        words = set(re.findall(r"[\w\u0600-\u06FF]+", f"{s.name} {s.display_name or ''} {s.description or ''}".lower()))
        return bool(q & words)

    full = [s for es, s in active if len(active) <= 2 or relevant(s)]
    lines = ["Your enabled skills:"] + [f"- {s.name}: {s.description or ''}" for es, s in active]
    for s in full:
        lines.append(f"\n### Skill: {s.display_name or s.name}\n{s.instructions or ''}")
        session.add(SkillUsage(employee_id=employee_id, skill_id=s.id, task_id=task_id, context=context))
    if full:
        await session.commit()
    return "\n".join(lines)


def extract_zip_skill(data: bytes):
    z = zipfile.ZipFile(io.BytesIO(data))
    infos = z.infolist()
    if len(infos) > 200:
        raise ValueError("Skill ZIP has too many entries (max 200)")
    # Decompression-bomb guard: cap total uncompressed size up front.
    if sum(i.file_size for i in infos) > 10_000_000:
        raise ValueError("Skill ZIP uncompressed size too large (max 10MB)")
    names = [i.filename for i in infos]
    # Duplicate entry names: zipfile reads by name resolve to the LAST
    # entry, so a zip listing "SKILL.md" twice would silently import
    # the second copy while looking like the first. Reject outright,
    # matching backup import ("Backup contains duplicate entries").
    if len(set(names)) != len(names):
        raise ValueError("Skill ZIP contains duplicate entries")
    # The skill file is an entry whose basename is exactly SKILL.md.
    # A suffix match also caught "__MACOSX/._SKILL.md" (the AppleDouble
    # sidecar macOS adds to every zip) and names like "notskill.md";
    # when the sidecar came first it was imported instead of the real
    # skill, yielding a blank skill named "skill". Prefer the
    # shallowest candidate so a root SKILL.md wins over nested copies.
    md = [
        n
        for n in names
        if n.rsplit("/", 1)[-1].lower() == "skill.md"
        and "__MACOSX" not in n.split("/")
    ]
    md.sort(key=lambda n: (n.count("/"), n))
    if not md:
        raise ValueError("No SKILL.md in zip")
    if z.getinfo(md[0]).file_size > 1_000_000:
        raise ValueError("SKILL.md too large (max 1MB)")
    text = z.read(md[0]).decode("utf-8", "replace")
    extra = []
    extra_total = 0
    for n in names:
        if n != md[0] and "__MACOSX" not in n.split("/") and n.lower().endswith((".py", ".sh", ".js", ".md", ".txt")) and z.getinfo(n).file_size < 200000:
            extra_total += z.getinfo(n).file_size
            if extra_total > 2_000_000:
                break
            extra.append(z.read(n).decode("utf-8", "replace"))
    return text, "\n".join(extra)
