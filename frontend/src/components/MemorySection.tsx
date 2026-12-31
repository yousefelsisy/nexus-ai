import { useCallback, useEffect, useRef, useState } from 'react'
import { notify, undoableDelete } from './Toasts'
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
  company: "شركة",
  employee: "موظف",
  task: "مهمة",
  user: "مستخدم",
}

export function MemorySection({ companyId }: { companyId: string }) {
  const [memories, setMemories] = useState<MemoryPublic[]>([])
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<{ msg: string; retry: boolean } | null>(null)
  const [query, setQuery] = useState('')
  const [scopeFilter, setScopeFilter] = useState('')
  const [showArchived, setShowArchived] = useState(false)
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [scope, setScope] = useState<MemoryScope>('company')
  const [employeeId, setEmployeeId] = useState('')
  const [pinned, setPinned] = useState(false)
  const [editing, setEditing] = useState<MemoryPublic | null>(null)
  const [hasLoaded, setHasLoaded] = useState(false)
  const [searched, setSearched] = useState(false)
  const seqRef = useRef(0)

  const load = useCallback(async () => {
    const seq = ++seqRef.current
    setLoading(true)
    const [mems, emps, userMems] = await Promise.allSettled([
      listMemories({ company_id: companyId, include_archived: showArchived }),
      listEmployees(companyId),
      // user-scope memories have no company; include them too
      listMemories({ scope: 'user', include_archived: showArchived }),
    ])
    if (seqRef.current !== seq) return
    if (mems.status === 'fulfilled') {
      const extra = userMems.status === 'fulfilled'
        ? userMems.value.filter((m) => !mems.value.some((x) => x.id === m.id)) : []
      setMemories([...mems.value, ...extra])
    }
    if (emps.status === 'fulfilled') setEmployees(emps.value)
    const failed = [mems, emps, userMems].some(r => r.status === 'rejected')
    setError(failed ? { msg: t("فشل تحميل الذاكرة"), retry: true } : null)
    setHasLoaded(true)
    setLoading(false)
  }, [companyId, showArchived])

  useEffect(() => {
    load()
  }, [load])

  const handleSearch = async () => {
    if (!query.trim()) {
      setSearched(false)
      load()
      return
    }
    setSearched(true)
    const seq = ++seqRef.current
    setLoading(true)
    try {
      const rows = await searchMemories(query.trim(), companyId)
      if (seqRef.current !== seq) return
      setMemories(rows); setError(null); setHasLoaded(true)
    } catch (e) {
      if (seqRef.current === seq) setError({ msg: friendlyError(e, t("فشل البحث")), retry: true })
    } finally {
      if (seqRef.current === seq) setLoading(false)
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
    if (!title.trim() || !content.trim()) {
      setError({ msg: t("املأ جميع الحقول المطلوبة"), retry: false })
      // Land on the first empty field, not the Add button, so the
      // user can fix it without hunting (sweep 2026-12-31 07:54).
      document.getElementById(!title.trim() ? 'memory-title' : 'memory-content')?.focus()
      return
    }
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
      setError({ msg: friendlyError(e, t("فشل الحفظ")), retry: true })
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
    <div className="memory-section">
      <div className="section-header"><h2>{t("الذاكرة")}</h2></div>
      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error.msg}</span>
          {error.retry && <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>}
        </div>
      )}

      <div className="memory-toolbar">
        <input
          type="text"
          aria-label={t("بحث في الذاكرة")}
          placeholder={t("ابحث في الذاكرة...")}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
            // Clearing a search must restore the full list at once;
            // stale no-match results stayed until Search was clicked.
            if (!e.target.value.trim() && searched) { setSearched(false); load() }
          }}
          onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && handleSearch()}
        />
        <button className="btn btn-primary" onClick={handleSearch}>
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
              {t(label)}
            </option>
          ))}
        </select>
        <label className="memory-check">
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
            try { await runRetention(companyId); load() }
            catch (e) { setError({ msg: friendlyError(e, t("فشل التنفيذ")), retry: true }) }
          }}
        >
          {t("تشغيل الاحتفاظ")}
        </button>
      </div>

      <div className="card memory-form">
        <h3>{editing ? t("تعديل ذاكرة") : t("ذاكرة جديدة")}</h3>
        <div className="memory-form-grid">
          <input
            id="memory-title"
            type="text"
            aria-label={t("العنوان")}
            placeholder={t("العنوان")}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <textarea
            id="memory-content"
            aria-label={t("المحتوى")}
            placeholder={t("المحتوى")}
            rows={3}
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
          <div className="memory-form-row">
            <select
              aria-label={t("النطاق")}
              value={scope}
              disabled={!!editing}
              onChange={(e) => setScope(e.target.value as MemoryScope)}
            >
              {Object.entries(SCOPE_LABELS).map(([v, label]) => (
                <option key={v} value={v}>
                  {t(label)}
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
            <label className="memory-check">
              <input
                type="checkbox"
                checked={pinned}
                onChange={(e) => setPinned(e.target.checked)}
              />
              {t("مثبّتة")}
            </label>
            <button className="btn btn-primary" onClick={handleSubmit}>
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

      {loading && memories.length === 0 && !hasLoaded ? (
        <div className="section-loading" role="status">{t("جاري التحميل...")}</div>
      ) : visible.length === 0 && hasLoaded && !error ? (
        <p className="empty-state">{searched || scopeFilter ? t("لا نتائج") : t("لا توجد ذكريات بعد.")}</p>
      ) : visible.length === 0 ? null : (
        <div className="memory-grid">
          {visible.map((m) => (
            <div key={m.id} className="card memory-card">
              <div className="memory-card-head">
                <strong>{m.title}</strong>
                <span className="status-badge">{SCOPE_LABELS[m.scope] ? t(SCOPE_LABELS[m.scope]) : m.scope}</span>
                {m.pinned && <span className="status-badge">{t("مثبّتة")}</span>}
                {m.archived && <span className="status-badge">{t("مؤرشفة")}</span>}
                {m.source === 'auto' && <span className="status-badge">{t("تلقائية")}</span>}
              </div>
              <p>{m.content}</p>
              <div className="memory-card-actions">
                <button
                  className="btn btn-secondary"
                  data-memory-pin={m.id}
                  onClick={async () => {
                    try { await togglePinMemory(m.id, !m.pinned); await load(); requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-memory-pin="${m.id}"]`)?.focus()) }
                    catch (e) { setError({ msg: friendlyError(e, t("فشل التنفيذ")), retry: true }) }
                  }}
                >
                  {m.pinned ? t("إلغاء التثبيت") : t("تثبيت")}
                </button>
                <button className="btn btn-secondary" onClick={() => startEdit(m)}>
                  {t("تعديل")}
                </button>
                <button
                  className="btn btn-secondary"
                  data-memory-archive={m.id}
                  onClick={async () => {
                    try { await updateMemory(m.id, { archived: !m.archived }); await load(); requestAnimationFrame(() => (document.querySelector<HTMLElement>(`[data-memory-archive="${m.id}"]`) || document.querySelector<HTMLElement>('.memory-toolbar input'))?.focus()) }
                    catch (e) { setError({ msg: friendlyError(e, t("فشل التنفيذ")), retry: true }) }
                  }}
                >
                  {m.archived ? t("إلغاء الأرشفة") : t("أرشفة")}
                </button>
                <button
                  className="btn btn-danger"
                  data-memory-delete
                  onClick={() => {
                    const index = memories.findIndex(x => x.id === m.id)
                    setMemories(prev => prev.filter(x => x.id !== m.id))
                    undoableDelete({
                      message: t("حُذفت الذاكرة «{0}».", { 0: m.title }),
                      commit: async () => { await deleteMemory(m.id); notify('success', t("تم حذف الذاكرة")) },
                      // Re-insert only this memory at its old spot;
                      // a snapshot restore would wipe intervening edits.
                      onRestore: () => setMemories(prev => {
                        if (prev.some(x => x.id === m.id)) return prev
                        const next = [...prev]
                        next.splice(Math.min(Math.max(index, 0), next.length), 0, m)
                        return next
                      }),
                    })
                    // Deleted card unmounts: keep keyboard focus in
                    // the list instead of dropping it to <body>.
                    requestAnimationFrame(() => {
                      (document.querySelector<HTMLElement>('[data-memory-delete]')
                        || document.querySelector<HTMLElement>('.memory-toolbar input'))?.focus()
                    })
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
