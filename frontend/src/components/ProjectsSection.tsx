import { useCallback, useEffect, useRef, useState } from 'react'
import { t, formatDate } from '../i18n'
import { friendlyError } from '../shared/errors'
import { requestCountsRefresh } from '../shared/countsRefresh'
import { notify, undoableDelete, undoableEdit } from './Toasts'
import {
  ProjectPublic, ProjectStatus, listProjects, createProject, updateProject, deleteProject,
} from '../api/projects'

const STATUS_LABELS: Record<ProjectStatus, string> = {
  active: "قيد العمل",
  unfinished: "لم يكتمل بعد",
  completed: "مكتمل",
  archived: "مؤرشف",
}

export function ProjectsSection({ companyId }: { companyId: string | null }) {
  const [projects, setProjects] = useState<ProjectPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState('')
  const [query, setQuery] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [status, setStatus] = useState<ProjectStatus>('active')
  const [folder, setFolder] = useState('')
  const [linkCompany, setLinkCompany] = useState(false)
  const [editing, setEditing] = useState<ProjectPublic | null>(null)
  const [busy, setBusy] = useState(false)
  const [hasLoaded, setHasLoaded] = useState(false)
  const seqRef = useRef(0)

  const load = useCallback(async () => {
    const seq = ++seqRef.current
    setLoading(true)
    try {
      const rows = await listProjects()
      if (seqRef.current !== seq) return
      setProjects(rows)
      setError(null)
      setHasLoaded(true)
    } catch (e) {
      // Keep the previous projects on a failed refetch/filter change.
      if (seqRef.current === seq) {
        setError(friendlyError(e, t("فشل تحميل المشاريع")))
        setHasLoaded(true)
      }
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const reset = () => {
    setName(''); setDescription(''); setStatus('active'); setFolder('')
    setLinkCompany(false); setEditing(null)
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim() || busy) return
    setBusy(true)
    try {
      const data = {
        name: name.trim(),
        description: description.trim() || null,
        status,
        folder_path: folder.trim() || null,
        company_id: linkCompany ? companyId : null,
      }
      if (editing) await updateProject(editing.id, data)
      else await createProject(data)
      requestCountsRefresh()
      notify('success', t("تم حفظ المشروع"))
      reset()
      // Reset empties the name, which disables the focused submit
      // button and drops focus to <body>; return to the name field.
      document.getElementById('project-name')?.focus()
      await load()
    } catch (err) {
      setError(friendlyError(err, t("فشل حفظ المشروع")))
    } finally {
      setBusy(false)
    }
  }

  const startEdit = (p: ProjectPublic) => {
    setEditing(p); setName(p.name); setDescription(p.description || '')
    setStatus(p.status); setFolder(p.folder_path || '')
    setLinkCompany(!!p.company_id && p.company_id === companyId)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const changeStatus = async (p: ProjectPublic, next: ProjectStatus) => {
    try {
      await updateProject(p.id, { status: next })
      await load()
      requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-project-id="${p.id}"]`)?.focus())
      undoableEdit(t("تم حفظ المشروع"), async () => {
        // Only revert if the status is still the one this edit set;
        // a newer change must not be clobbered by an old Undo toast.
        const current = (await listProjects()).find(x => x.id === p.id)
        if (!current || current.status !== next) throw new Error('superseded')
        await updateProject(p.id, { status: p.status })
        await load()
      })
    } catch (err) {
      setError(friendlyError(err, t("فشل حفظ المشروع")))
    }
  }

  const remove = (p: ProjectPublic) => {
    // Undoable delete: the project (never its folder) is deleted via
    // API only after the undo window closes.
    const index = projects.findIndex(x => x.id === p.id)
    setProjects(prev => prev.filter(x => x.id !== p.id))
    undoableDelete({
      message: t("حُذف المشروع «{0}». لن يُحذف مجلده من الجهاز.", { 0: p.name }),
      commit: async () => { await deleteProject(p.id); notify('success', t("تم حذف المشروع")) },
      onRestore: () => setProjects(prev => {
        if (prev.some(x => x.id === p.id)) return prev
        const next = [...prev]
        next.splice(Math.min(Math.max(index, 0), next.length), 0, p)
        return next
      }),
    })
    // Deleted card unmounts: keep keyboard focus in the list.
    requestAnimationFrame(() => {
      (document.querySelector<HTMLElement>('[data-project-delete]')
        || document.querySelector<HTMLElement>('main input[type="search"], main input[placeholder]'))?.focus()
    })
  }

  // Counts above are from the full list; the status filter only
  // narrows what is shown, never the chip totals.
  const visible = projects.filter(p =>
    (!filter || p.status === filter) &&
    (!query.trim() || `${p.name} ${p.description || ''} ${p.folder_path}`.toLowerCase().includes(query.trim().toLowerCase())))
  const counts = {
    active: projects.filter(p => p.status === 'active').length,
    unfinished: projects.filter(p => p.status === 'unfinished').length,
    completed: projects.filter(p => p.status === 'completed').length,
    archived: projects.filter(p => p.status === 'archived').length,
  }

  return (
    <div className="projects-section">
      <div className="section-header"><h2>{t("المشاريع")}</h2></div>
      <p className="muted" style={{ marginBottom: 24 }}>
        {t("مشاريعك القديمة والجارية، كل مشروع في مكانه وبمجلده الخاص.")}
      </p>
      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>
        </div>
      )}

      <div className="summary-strip" aria-label={t("المشاريع")}>
        <span className="summary-chip">{t("قيد العمل")}: {counts.active}</span>
        <span className="summary-chip">{t("لم يكتمل بعد")}: {counts.unfinished}</span>
        <span className="summary-chip">{t("مكتمل")}: {counts.completed}</span>
        <span className="summary-chip">{t("مؤرشف")}: {counts.archived}</span>
      </div>

      <form className="card project-form" onSubmit={submit}>
        <h3>{editing ? t("تعديل مشروع") : t("مشروع جديد")}</h3>
        <div className="form-group">
          <label htmlFor="project-name">{t("اسم المشروع")}</label>
          <input id="project-name" required value={name} onChange={e => setName(e.target.value)}
            aria-describedby={name && !name.trim() ? 'project-name-hint' : undefined} />
          {name && !name.trim() && (
            <p id="project-name-hint" className="muted" role="status" style={{ margin: '6px 0 0' }}>
              {t("لا يمكن ترك هذا الحقل فارغًا.")}
            </p>
          )}
        </div>
        <div className="form-group">
          <label htmlFor="project-desc">{t("الوصف")}</label>
          <textarea id="project-desc" rows={3} value={description} onChange={e => setDescription(e.target.value)} />
        </div>
        <div className="projects-toolbar" style={{ marginBottom: 0 }}>
          <div className="form-group" style={{ flex: '0 1 220px' }}>
            <label htmlFor="project-status">{t("الحالة")}</label>
            <select id="project-status" value={status} onChange={e => setStatus(e.target.value as ProjectStatus)}>
              {(Object.keys(STATUS_LABELS) as ProjectStatus[]).map(s => (
                <option key={s} value={s}>{t(STATUS_LABELS[s])}</option>
              ))}
            </select>
          </div>
          <div className="form-group" style={{ flex: '1 1 300px' }}>
            <label htmlFor="project-folder">{t("مجلد المشروع")}</label>
            <input id="project-folder" dir="ltr" value={folder} onChange={e => setFolder(e.target.value)}
              placeholder={t("اتركه فارغًا لإنشاء مجلد خاص تلقائيًا")} />
          </div>
        </div>
        {companyId && (
          <label className="memory-check">
            <input type="checkbox" checked={linkCompany} onChange={e => setLinkCompany(e.target.checked)} />
            {t("ربط بالشركة الحالية")}
          </label>
        )}
        <div className="project-actions">
          <button type="submit" className="btn btn-primary" disabled={busy || !name.trim()}>
            {editing ? t("حفظ التعديل") : t("إضافة مشروع")}
          </button>
          {editing && <button type="button" className="btn btn-secondary" onClick={reset}>{t("إلغاء")}</button>}
        </div>
      </form>

      <div className="projects-toolbar">
        <input type="search" className="projects-search" aria-label={t("بحث في المشاريع")} placeholder={t("ابحث في المشاريع...")}
          value={query} onChange={e => setQuery(e.target.value)} />
        <select aria-label={t("تصفية حسب الحالة")} value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="">{t("كل الحالات")}</option>
          {(Object.keys(STATUS_LABELS) as ProjectStatus[]).map(s => (
            <option key={s} value={s}>{t(STATUS_LABELS[s])}</option>
          ))}
        </select>
      </div>

      {loading && projects.length === 0 && !hasLoaded ? (
        <div className="section-loading" role="status">{t("جاري التحميل...")}</div>
      ) : visible.length === 0 && hasLoaded && !error ? (
        <p className="empty-state">{query.trim() ? t("لا توجد مشاريع مطابقة لبحثك.") : t("لا توجد مشاريع بعد. أضف أول مشروع من النموذج بالأعلى.")}</p>
      ) : visible.length === 0 ? null : (
        <div className="project-grid">
          {visible.map(p => (
            <article key={p.id} className="card project-card" data-project-id={p.id} tabIndex={-1}>
              <div className="project-card-head">
                <h3>{p.name}</h3>
                <span className={`status-badge status-${p.status === 'completed' ? 'completed' : p.status === 'archived' ? 'unknown' : 'running'}`}>
                  {t(STATUS_LABELS[p.status] || p.status)}
                </span>
              </div>
              {p.description && <p>{p.description}</p>}
              <div>
                <strong>{t("مجلد المشروع")}</strong>
                <div className="project-folder" style={{ marginTop: 8 }}>{p.folder_path}</div>
              </div>
              <p className="muted">{t("آخر تحديث")}: <span dir="auto">{formatDate(p.updated_at)}</span></p>
              <div className="project-actions">
                <button type="button" className="btn btn-secondary" onClick={() => startEdit(p)}>{t("تعديل")}</button>
                {p.status !== 'completed' && (
                  <button type="button" className="btn btn-primary" onClick={() => changeStatus(p, 'completed')}>
                    {t("وضع علامة مكتمل")}
                  </button>
                )}
                {p.status === 'completed' && (
                  <button type="button" className="btn btn-secondary" onClick={() => changeStatus(p, 'active')}>
                    {t("إعادة فتح")}
                  </button>
                )}
                {p.status !== 'archived' && (
                  <button type="button" className="btn btn-ghost" onClick={() => changeStatus(p, 'archived')}>{t("أرشفة")}</button>
                )}
                <button type="button" className="btn btn-danger" data-project-delete onClick={() => remove(p)}>{t("حذف")}</button>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
