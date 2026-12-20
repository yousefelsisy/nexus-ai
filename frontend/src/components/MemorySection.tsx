import { useCallback, useEffect, useState } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  MemoryPublic,
  MemoryScope,
  listMemories,
  searchMemories,
  createMemory,
  updateMemory,
  deleteMemory,
  togglePinMemory,
  runRetention,
} from '../api/memory'
import { listEmployees, EmployeePublic } from '../api/employees'
import { t } from '../i18n'

const SCOPE_LABELS: Record<string, string> = {
  company: t("شركة"),
  employee: t("موظف"),
  task: t("مهمة"),
  user: t("مستخدم"),
}

export function MemorySection({ companyId }: { companyId: string }) {
  const [memories, setMemories] = useState<MemoryPublic[]>([])
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [scopeFilter, setScopeFilter] = useState('')
  const [showArchived, setShowArchived] = useState(false)
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [scope, setScope] = useState<MemoryScope>('company')
  const [employeeId, setEmployeeId] = useState('')
  const [pinned, setPinned] = useState(false)
  const [editing, setEditing] = useState<MemoryPublic | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [mems, emps] = await Promise.all([
        listMemories({ company_id: companyId, include_archived: showArchived }),
        listEmployees(companyId).catch(() => []),
      ])
      // user-scope memories have no company; include them too
      const userMems = await listMemories({ scope: 'user', include_archived: showArchived }).catch(
        () => [],
      )
      const merged = [...mems, ...userMems.filter((m) => !mems.some((x) => x.id === m.id))]
      setMemories(merged)
      setEmployees(emps)
    } catch (e) {
      setError(friendlyError(e, t("فشل تحميل الذاكرة")))
    } finally {
      setLoading(false)
    }
  }, [companyId, showArchived])

  useEffect(() => {
    load()
  }, [load])

  const handleSearch = async () => {
    if (!query.trim()) {
      load()
      return
    }
    setLoading(true)
    setError(null)
    try {
      setMemories(await searchMemories(query.trim(), companyId))
    } catch (e) {
      setError(friendlyError(e, t("فشل البحث")))
    } finally {
      setLoading(false)
    }
  }

  const resetForm = () => {
    setTitle('')
    setContent('')
    setScope('company')
    setEmployeeId('')
    setPinned(false)
    setEditing(null)
  }

  const handleSubmit = async () => {
    if (!title.trim() || !content.trim()) return
    setError(null)
    try {
      if (editing) {
        await updateMemory(editing.id, { title, content, pinned })
      } else {
        await createMemory({
          title,
          content,
          scope,
          company_id: scope === 'user' ? null : companyId,
          employee_id: scope === 'employee' ? employeeId || null : null,
          pinned,
        })
      }
      resetForm()
      notify('success', t("تم حفظ الذاكرة"))
      load()
    } catch (e) {
      setError(friendlyError(e, t("فشل الحفظ")))
    }
  }

  const startEdit = (m: MemoryPublic) => {
    setEditing(m)
    setTitle(m.title)
    setContent(m.content)
    setScope(m.scope)
    setPinned(m.pinned)
  }

  const visible = scopeFilter ? memories.filter((m) => m.scope === scopeFilter) : memories

  return (
    <div>
      <h2>{t("الذاكرة")}</h2>
      {error && <div className="error-message">{error}</div>}

      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
        <input
          aria-label={t("بحث في الذاكرة")}
          placeholder={t("ابحث في الذاكرة...")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
        />
        <button className="btn" onClick={handleSearch}>
          {t("بحث")}
        </button>
        <select
          aria-label={t("تصفية حسب النطاق")}
          value={scopeFilter}
          onChange={(e) => setScopeFilter(e.target.value)}
        >
          <option value="">{t("كل النطاقات")}</option>
          {Object.entries(SCOPE_LABELS).map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <input
            type="checkbox"
            checked={showArchived}
            onChange={(e) => setShowArchived(e.target.checked)}
          />
          {t("إظهار المؤرشفة")}
        </label>
        <button
          className="btn btn-secondary"
          onClick={async () => {
            await runRetention(companyId)
            load()
          }}
        >
          {t("تشغيل الاحتفاظ")}
        </button>
      </div>

      <div className="card" style={{ marginBottom: 24, padding: 20 }}>
        <h3>{editing ? t("تعديل ذاكرة") : t("ذاكرة جديدة")}</h3>
        <div style={{ display: 'grid', gap: 12 }}>
          <input
            aria-label={t("العنوان")}
            placeholder={t("العنوان")}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <textarea
            aria-label={t("المحتوى")}
            placeholder={t("المحتوى")}
            rows={3}
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
            <select
              aria-label={t("النطاق")}
              value={scope}
              disabled={!!editing}
              onChange={(e) => setScope(e.target.value as MemoryScope)}
            >
              {Object.entries(SCOPE_LABELS).map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
            {scope === 'employee' && !editing && (
              <select
                aria-label={t("الموظف")}
                value={employeeId}
                onChange={(e) => setEmployeeId(e.target.value)}
              >
                <option value="">{t("اختر موظفًا")}</option>
                {employees.map((emp) => (
                  <option key={emp.id} value={emp.id}>
                    {emp.name}
                  </option>
                ))}
              </select>
            )}
            <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input
                type="checkbox"
                checked={pinned}
                onChange={(e) => setPinned(e.target.checked)}
              />
              {t("مثبّتة")}
            </label>
            <button className="btn" onClick={handleSubmit}>
              {editing ? t("حفظ التعديل") : t("إضافة")}
            </button>
            {editing && (
              <button className="btn btn-secondary" onClick={resetForm}>
                {t("إلغاء")}
              </button>
            )}
          </div>
        </div>
      </div>

      {loading ? (
        <div className="section-loading">{t("جاري التحميل...")}</div>
      ) : visible.length === 0 ? (
        <p>{t("لا توجد ذكريات بعد.")}</p>
      ) : (
        <div style={{ display: 'grid', gap: 16 }}>
          {visible.map((m) => (
            <div key={m.id} className="card" style={{ padding: 20 }}>
              <div
                style={{
                  display: 'flex',
                  gap: 10,
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  marginBottom: 10,
                }}
              >
                <strong>{m.title}</strong>
                <span className="status-badge">{SCOPE_LABELS[m.scope] || m.scope}</span>
                {m.pinned && <span className="status-badge">{t("مثبّتة")}</span>}
                {m.archived && <span className="status-badge">{t("مؤرشفة")}</span>}
                {m.source === 'auto' && <span className="status-badge">{t("تلقائية")}</span>}
              </div>
              <p style={{ margin: '0 0 14px', lineHeight: 1.8 }}>{m.content}</p>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <button
                  className="btn btn-secondary"
                  onClick={async () => {
                    await togglePinMemory(m.id, !m.pinned)
                    load()
                  }}
                >
                  {m.pinned ? t("إلغاء التثبيت") : t("تثبيت")}
                </button>
                <button className="btn btn-secondary" onClick={() => startEdit(m)}>
                  {t("تعديل")}
                </button>
                <button
                  className="btn btn-secondary"
                  onClick={async () => {
                    await updateMemory(m.id, { archived: !m.archived })
                    load()
                  }}
                >
                  {m.archived ? t("إلغاء الأرشفة") : t("أرشفة")}
                </button>
                <button
                  className="btn btn-danger"
                  onClick={async () => {
                    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
                    await deleteMemory(m.id)
      notify('success', t("تم حذف الذاكرة"))
                    load()
                  }}
                >
                  {t("حذف")}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
