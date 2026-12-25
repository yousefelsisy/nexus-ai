import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { t, tDynamic, formatDateTime, formatDate } from '../i18n'
import { adminBoard } from '../api/skills'

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="error-message error-state" role="alert">
      <span>{message}</span>
      <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>{t("إعادة المحاولة")}</button>
    </div>
  )
}

export function Drawer({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return createPortal(
    <div className="drawer-overlay" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={title} onClick={e => e.stopPropagation()}>
        <div className="drawer-head"><h3>{title}</h3>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label={t("إغلاق")}>×</button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>, document.body
  )
}

export function EmployeeDrawer({ employee, departmentName, managerName, onClose, onEdit }: any) {
  if (!employee) return null
  const perms = [
    ['can_edit_office', t("تعديل المكتب")], ['can_hire', t("توظيف")],
    ['can_create_department', t("إنشاء قسم")], ['can_fire', t("فصل موظف")],
    ['can_manage_tasks', t("إدارة المهام")], ['can_manage_memory', t("إدارة الذاكرة")],
  ].filter(([k]) => employee[k])
  return (
    <Drawer title={employee.name} onClose={onClose}>
      <p className="drawer-role">{employee.role}</p>
      <dl className="detail-list">
        <div><dt>{t("الحالة")}</dt><dd>{tDynamic(employee.status)}</dd></div>
        <div><dt>{t("الرتبة")}</dt><dd>{tDynamic(employee.rank)}</dd></div>
        {departmentName && <div><dt>{t("القسم")}</dt><dd>{departmentName}</dd></div>}
        {managerName && <div><dt>{t("المدير المباشر")}</dt><dd>{managerName}</dd></div>}
        {employee.provider_model_id && <div><dt>{t("الموديل")}</dt><dd dir="ltr">{employee.provider_model_id}</dd></div>}
        <div><dt>{t("نطاقات الذاكرة")}</dt><dd>{(employee.memory_scopes || []).map((s: string) => tDynamic(s)).join(', ') || '—'}</dd></div>
      </dl>
      {employee.system_prompt && <><h4>{t("تعليمات الموظف:")}</h4><p className="drawer-text">{employee.system_prompt}</p></>}
      <h4>{t("الصلاحيات")}</h4>
      {perms.length ? <div className="chip-row">{perms.map(([, label]: any) => <span key={label} className="badge">{label}</span>)}</div>
        : <p className="muted">{t("لا صلاحيات إضافية")}</p>}
      {onEdit && <button type="button" className="btn btn-primary drawer-cta" onClick={() => onEdit(employee)}>{t("تعديل")}</button>}
    </Drawer>
  )
}

export function TaskDrawer({ task, employeeName, onClose, onRun }: any) {
  if (!task) return null
  return (
    <Drawer title={task.title} onClose={onClose}>
      <span className="badge">{tDynamic(task.status)}</span>
      <dl className="detail-list">
        {employeeName && <div><dt>{t("الموظف")}</dt><dd>{employeeName}</dd></div>}
        <div><dt>{t("أُنشئت في")}</dt><dd dir="auto">{formatDateTime(task.created_at)}</dd></div>
        {task.finished_at && <div><dt>{t("انتهت في")}</dt><dd dir="auto">{formatDateTime(task.finished_at)}</dd></div>}
        {task.cost_usd != null && <div><dt>{t("التكلفة")}</dt><dd dir="ltr">${Number(task.cost_usd).toFixed(4)}</dd></div>}
        {(task.prompt_tokens != null || task.completion_tokens != null) &&
          <div><dt>{t("الرموز")}</dt><dd dir="ltr">{task.prompt_tokens ?? 0} / {task.completion_tokens ?? 0}</dd></div>}
      </dl>
      <h4>{t("التوجيه")}</h4><p className="drawer-text">{task.prompt}</p>
      {task.result_text && <><h4>{t("النتيجة:")}</h4><pre className="drawer-pre">{task.result_text}</pre></>}
      {task.error && <><h4>{t("خطأ:")}</h4><p className="drawer-text error-text">{task.error}</p></>}
      {task.status === 'queued' && onRun &&
        <button type="button" className="btn btn-primary drawer-cta" onClick={() => onRun(task.id)}>{t("تنفيذ")}</button>}
    </Drawer>
  )
}

export function OnboardingWizard({ hasCompany, hasProvider, hasCeo, hasTask, onNavigate }: {
  hasCompany: boolean; hasProvider: boolean; hasCeo: boolean; hasTask: boolean; onNavigate: (v: string) => void
}) {
  const [dismissed, setDismissed] = useState(() => localStorage.getItem('nexus-onboarding-dismissed') === '1')
  const steps = [
    { done: hasCompany, label: t("أنشئ شركتك"), view: 'companies' },
    { done: hasProvider, label: t("اربط مزود خدمة"), view: 'providers' },
    { done: hasCeo, label: t("وظّف المدير التنفيذي"), view: 'employees' },
    { done: hasTask, label: t("أنشئ أول مهمة"), view: 'tasks' },
  ]
  if (dismissed || steps.every(s => s.done)) return null
  const next = steps.find(s => !s.done)
  return (
    <section className="card onboarding" aria-label={t("ابدأ من هنا")}>
      <div className="onboarding-head">
        <h3>{t("ابدأ من هنا")}</h3>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => { localStorage.setItem('nexus-onboarding-dismissed', '1'); setDismissed(true) }}>{t("إخفاء")}</button>
      </div>
      <ol className="onboarding-steps">
        {steps.map((s, i) => (
          <li key={s.label} className={s.done ? 'done' : s === next ? 'current' : ''}>
            <span className="step-dot" aria-hidden="true">{s.done ? '✓' : i + 1}</span><span>{s.label}</span>
          </li>
        ))}
      </ol>
      {next && <button type="button" className="btn btn-primary" onClick={() => onNavigate(next.view)}>{next.label}</button>}
    </section>
  )
}

export function ActivityFeed({ tasks, approvals }: { tasks: any[]; approvals: number }) {
  const items = [...tasks]
    .sort((a, b) => +new Date(b.updated_at || b.created_at) - +new Date(a.updated_at || a.created_at))
    .slice(0, 8)
  if (!items.length && !approvals) return null
  return (
    <section aria-label={t("سجل النشاط")}>
      <h3 className="subsection-title">{t("سجل النشاط")}</h3>
      <ul className="activity-feed">
        {approvals > 0 && <li><span className="activity-dot warn" /><span>{t("موافقات معلقة")}: {approvals}</span></li>}
        {items.map(x => (
          <li key={x.id}><span className={`activity-dot ${x.status}`} />
            <span className="activity-title">{x.title}</span>
            <span className="badge">{tDynamic(x.status)}</span>
            <time dir="auto">{formatDateTime(x.updated_at || x.created_at)}</time>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function NotificationsCenter({ companyId, onNavigate }: { companyId: string | null; onNavigate: (v: string) => void }) {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<any[]>([])
  const [count, setCount] = useState(0)
  const wrapRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => { if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDoc); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDoc); document.removeEventListener('keydown', onKey) }
  }, [open])
  useEffect(() => {
    if (!companyId) return
    const load = () => adminBoard(companyId).then((r: any) => {
      setCount(r.count ?? (r.items?.length || 0))
      setItems(r.items || r.pending || [])
    }).catch(() => {})
    load(); const i = setInterval(load, 30000); return () => clearInterval(i)
  }, [companyId])
  return (
    <div className="notif-wrap" ref={wrapRef}>
      <button type="button" className="nav_button" aria-label={t("الإشعارات")} aria-expanded={open}
        onClick={() => setOpen(o => !o)}>
        <span className="nav_icon" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"/></svg>
        </span>
        <span className="nav_label">{t("الإشعارات")}</span>
        {count > 0 && <span className="nav_badge">{count}</span>}
      </button>
      {open && (
        <div className="notif-panel" role="dialog" aria-label={t("الإشعارات")}>
          <h4>{t("يحتاج ردك")}</h4>
          {items.length === 0
            ? <p className="muted">{count > 0 ? `${count}` : t("لا إشعارات جديدة")}</p>
            : <ul>{items.slice(0, 8).map((x: any, i: number) => (
                <li key={x.id || i}>{tDynamic(x.title) || x.summary || x.kind || t("يحتاج ردك")}</li>))}</ul>}
          <button type="button" className="btn btn-primary btn-sm" onClick={() => { setOpen(false); onNavigate('adminboard') }}>
            {t("فتح لوحة الأدمن")}
          </button>
        </div>
      )}
    </div>
  )
}
