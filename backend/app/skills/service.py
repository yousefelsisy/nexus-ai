"""Skill library: parse/import/seed/assign/inject."""

import io
import json
import re
import zipfile

from sqlalchemy import select

from app.models.skill import EmployeeSkill, Skill, SkillUsage

BUILTINS = [
    (
        "arabic-copywriting",
        "كتابة عربية تسويقية",
        "كتابة نصوص عربية واضحة ومقنعة للعملاء",
        "اكتب بعربية بسيطة وواضحة، جمل قصيرة، السعر والشحن والدفع عند الاستلام مذكورين بوضوح، من غير مبالغة أو وعود غير مؤكدة.",
    ),
    (
        "code-review",
        "مراجعة كود",
        "مراجعة الكود بحثًا عن الأخطاء والأمان والأداء",
        "راجع الكود: صحّة المنطق، حالات الحواف، الأمان والصلاحيات، الأداء، والاختبارات الناقصة. اذكر الملف والسطر واقترح إصلاحًا محددًا.",
    ),
    (
        "customer-support-ar",
        "خدمة عملاء بالعربية",
        "ردود مهذبة وصبورة على العملاء بالعربية",
        "كن مهذبًا وصبورًا حتى مع العميل الصعب. اجمع الاسم والعنوان ورقم الهاتف والمقاس قبل تأكيد أي طلب، ولا تعد بخصم غير معتمد.",
    ),
    (
        "research-summary",
        "بحث وتلخيص",
        "بحث من مصادر موثوقة وتلخيص بالمصادر",
        "ابحث في مصادر رسمية وموثوقة أولًا، لا تخترع أرقامًا، واذكر المصدر مع كل معلومة مهمة، وفرّق بين المؤكد وغير المؤكد.",
    ),
]


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "skill").lower()).strip("-") or "skill"


def parse_skill_md(text):
    name = desc = None
    body = text or ""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text or "", re.S)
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
        if not ex:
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
    lines = ["مهاراتك المفعّلة (Skills):"] + [f"- {s.name}: {s.description or ''}" for es, s in active]
    for s in full:
        lines.append(f"\n### مهارة: {s.display_name or s.name}\n{s.instructions or ''}")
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
    md = [n for n in names if n.lower().endswith("skill.md")]
    if not md:
        raise ValueError("No SKILL.md in zip")
    if z.getinfo(md[0]).file_size > 1_000_000:
        raise ValueError("SKILL.md too large (max 1MB)")
    text = z.read(md[0]).decode("utf-8", "replace")
    extra = []
    extra_total = 0
    for n in names:
        if n != md[0] and n.lower().endswith((".py", ".sh", ".js", ".md", ".txt")) and z.getinfo(n).file_size < 200000:
            extra_total += z.getinfo(n).file_size
            if extra_total > 2_000_000:
                break
            extra.append(z.read(n).decode("utf-8", "replace"))
    return text, "\n".join(extra)
