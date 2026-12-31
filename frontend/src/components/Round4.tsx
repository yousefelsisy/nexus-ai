import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { t, tDynamic, formatDateTime, formatDate } from '../i18n'
import { adminBoard } from '../api/skills'
import {
  clearNotifications, deleteNotification,
  listActionableNotifications, markAllNotificationsRead, markNotificationReadUx,
  notificationActionLabel, notificationBody, notificationNeeded, notificationTitle,
  notificationView, stashNotificationFocus,
  SYNC_EVENT, type ActionableNotification,
} from '../api/ux'

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="error-message error-state" role="alert">
      <span>{message}</span>
      <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>{t("إعادة المحاولة")}</button>
    </div>
  )
}

export function Drawer({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const closeRef = useRef<HTMLButtonElement>(null)
  // aria-modal drawer: move focus inside on open (it used to stay on
  // the covered card behind the overlay) and hand it back to the
  // opener on close instead of dropping it to <body> after Escape.
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    return () => {
      if (document.activeElement === document.body && opener?.isConnected) opener.focus()
    }
  }, [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return createPortal(
    <div className="drawer-overlay" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={title} onClick={e => e.stopPropagation()}>
        <div className="drawer-head"><h3>{title}</h3>
          <button type="button" ref={closeRef} className="btn btn-secondary btn-sm" onClick={onClose} aria-label={t("إغلاق")}>×</button>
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
        {employee.provider_connection_id && employee.provider_model_id && <div><dt>{t("الموديل")}</dt><dd dir="ltr">{employee.provider_model_id}</dd></div>}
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
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => {
          localStorage.setItem('nexus-onboarding-dismissed', '1'); setDismissed(true)
          requestAnimationFrame(() => {
            const h = document.querySelector<HTMLElement>('.app-content h2, main h2, h2')
            if (h) { h.tabIndex = -1; h.focus() }
          })
        }}>{t("إخفاء")}</button>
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

/**
 * Actionable notifications: each item says what happened, what is
 * needed from you, and carries a direct button to the place where it
 * is acted on. The panel animates open and closed, a single
 * notification can be deleted, and all of them can be cleared.
 * Live refresh comes from the device-sync stream; 30s polling is the
 * fallback. A failed refetch keeps the previous list on screen.
 */
export function NotificationsCenter({ companyId, onNavigate, view }: { companyId: string | null; onNavigate: (v: string) => void; view?: string }) {
  const [open, setOpen] = useState(false)
  const [closing, setClosing] = useState(false)
  const [items, setItems] = useState<ActionableNotification[]>([])
  const [count, setCount] = useState(0)
  const [adminCount, setAdminCount] = useState(0)
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [clearing, setClearing] = useState(false)
  const wrapRef = useRef<HTMLDivElement>(null)
  const seqRef = useRef(0)
  const closeTimerRef = useRef<number | null>(null)
  const companyRef = useRef(companyId)
  companyRef.current = companyId

  const reducedMotion = () => {
    try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches } catch { return false }
  }

  const closePanel = (returnFocus = true) => {
    if (!open || closing) return
    // Mega hunt cycle 8: closing (Escape/close/outside) while focus
    // was inside the panel dropped it to BODY. Return to the bell.
    if (returnFocus && wrapRef.current?.contains(document.activeElement)) {
      requestAnimationFrame(() => wrapRef.current?.querySelector<HTMLElement>(':scope > button')?.focus())
    }
    if (reducedMotion()) { setOpen(false); return }
    setClosing(true)
    closeTimerRef.current = window.setTimeout(() => {
      closeTimerRef.current = null
      setClosing(false)
      setOpen(false)
    }, 190)
  }
  const togglePanel = () => {
    if (open && !closing) closePanel()
    else if (!open) { setClosing(false); setOpen(true) }
  }
  useEffect(() => () => {
    if (closeTimerRef.current !== null) window.clearTimeout(closeTimerRef.current)
  }, [])

  const load = () => {
    if (!companyId) return
    const seq = ++seqRef.current
    const forCompany = companyId
    // A slow response for the previous company must never render
    // (or be acted on) under the new one. A failed refetch keeps
    // the previous list and shows a retry instead of emptying it.
    listActionableNotifications(forCompany)
      .then(r => {
        if (seqRef.current !== seq) return
        setItems(r.notifications); setCount(r.unread_count)
        setLoaded(true); setLoadError(null)
      })
      .catch(() => {
        if (seqRef.current === seq) {
          setLoaded(true)
          setLoadError(t("تعذر تحميل الإشعارات"))
        }
      })
    adminBoard(forCompany)
      .then((r: any) => { if (seqRef.current === seq) setAdminCount(r.count ?? 0) })
      .catch(() => {})
  }
  useEffect(() => {
    seqRef.current += 1
    setItems([]); setCount(0); setAdminCount(0)
    setLoaded(false); setLoadError(null); setDeletingId(null); setClearing(false)
    setOpen(false); setClosing(false)
    if (!companyId) return
    load()
    const onSync = (e: Event) => {
      if ((e as CustomEvent).detail?.companyId === companyId) load()
    }
    window.addEventListener(SYNC_EVENT, onSync)
    const i = setInterval(load, 30000)
    return () => { window.removeEventListener(SYNC_EVENT, onSync); clearInterval(i) }
  }, [companyId])

  // Navigating away (sidebar, hash edit, back/forward, shortcut)
  // closes the panel: it must not float over the new section.
  const viewRef = useRef(view)
  useEffect(() => {
    if (viewRef.current !== view) {
      viewRef.current = view
      if (open) closePanel()
    }
  }, [view, open])

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => { if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) closePanel() }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closePanel() }
    document.addEventListener('mousedown', onDoc); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDoc); document.removeEventListener('keydown', onKey) }
  }, [open, closing])

  const act = async (n: ActionableNotification) => {
    const view = notificationView(n)
    if (companyId && !n.is_read) {
      markNotificationReadUx(companyId, n.id).then(load).catch(() => {})
    }
    if (view) {
      stashNotificationFocus(n)
      closePanel(false)
      onNavigate(view)
    }
  }
  const markAll = async () => {
    if (!companyId) return
    try {
      await markAllNotificationsRead(companyId); load()
      // The button unmounts once nothing is unread; keep focus in
      // the panel instead of dropping it to <body>.
      requestAnimationFrame(() => wrapRef.current?.querySelector<HTMLElement>('.notif-close')?.focus())
    } catch { setLoadError(t("تعذر تحميل الإشعارات")) }
  }
  const removeOne = async (n: ActionableNotification) => {
    if (!companyId || deletingId) return
    const forCompany = companyId
    setDeletingId(n.id)
    // Let the row animate out, then commit. On failure the row stays
    // and an error with retry appears; nothing silently vanishes.
    await new Promise(r => setTimeout(r, reducedMotion() ? 0 : 170))
    try {
      await deleteNotification(forCompany, n.id)
      if (companyRef.current === forCompany) {
        setItems(prev => prev.filter(x => x.id !== n.id))
        if (!n.is_read) setCount(prev => Math.max(0, prev - 1))
        setLoadError(null)
        // The deleted row unmounts; keep keyboard focus in the
        // panel (next delete button, else the close button)
        // instead of dropping it to <body>.
        requestAnimationFrame(() => {
          const panel = wrapRef.current?.querySelector('.notif-panel')
          const next = panel?.querySelector<HTMLElement>('.notif-delete:not([disabled])')
            || panel?.querySelector<HTMLElement>('.notif-close')
          next?.focus()
        })
      }
    } catch {
      if (companyRef.current === forCompany) setLoadError(t("تعذر حذف الإشعار"))
    } finally {
      if (companyRef.current === forCompany) setDeletingId(null)
    }
  }
  const clearAll = async () => {
    if (!companyId || clearing || items.length === 0) return
    const forCompany = companyId
    setClearing(true)
    try {
      await clearNotifications(forCompany)
      if (companyRef.current === forCompany) {
        setItems([]); setCount(0); setLoadError(null)
        requestAnimationFrame(() => wrapRef.current?.querySelector<HTMLElement>('.notif-close')?.focus())
      }
    } catch {
      if (companyRef.current === forCompany) setLoadError(t("تعذر حذف الإشعار"))
    } finally {
      if (companyRef.current === forCompany) setClearing(false)
    }
  }
  const badge = count + adminCount

  return (
    <div className="notif-wrap" ref={wrapRef} data-tour="notifications">
      <button type="button" className="nav_button" aria-label={t("الإشعارات")} aria-expanded={open && !closing}
        onClick={togglePanel}>
        <span className="nav_icon" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"/></svg>
        </span>
        <span className="nav_label">{t("الإشعارات")}</span>
        {badge > 0 && <span className="nav_badge">{badge}</span>}
      </button>
      {open && (
        <div className={`notif-panel notif-panel-wide${closing ? ' is-closing' : ' is-opening'}`} role="dialog" aria-label={t("الإشعارات")}>
          <div className="notif-head">
            <h4>{t("يحتاج ردك")}</h4>
            {count > 0 && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={markAll}>
                {t("تعليم الكل كمقروء")}
              </button>
            )}
            {items.length > 0 && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={clearAll} disabled={clearing}>
                {t("مسح كل الإشعارات")}
              </button>
            )}
            <button type="button" className="btn btn-secondary btn-sm notif-close" onClick={() => closePanel()} aria-label={t("إغلاق")}>
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d="M5 5l14 14M19 5L5 19" /></svg>
            </button>
          </div>
          {loadError && (
            <div className="error-message notif-error" role="alert">
              <span>{loadError}</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>
            </div>
          )}
          {!loaded
            ? <p className="muted" role="status">{t("جاري التحميل...")}</p>
            : items.length === 0
              ? (!loadError && <p className="muted">{t("لا إشعارات جديدة")}</p>)
              : (
                <ul className="notif-list">
                  {items.slice(0, 10).map(n => {
                    const needed = notificationNeeded(n)
                    const view = notificationView(n)
                    return (
                      <li key={n.id} className={`notif-item${n.is_read ? '' : ' unread'}${deletingId === n.id ? ' is-deleting' : ''}`}>
                        <div className="notif-what">
                          {!n.is_read && <span className="notif-dot" aria-label={t("غير مقروء")} />}
                          <strong>{notificationTitle(n)}</strong>
                          <time dir="auto">{formatDateTime(n.created_at)}</time>
                          <button type="button" className="notif-delete" disabled={deletingId === n.id}
                            onClick={() => removeOne(n)}
                            aria-label={`${t("حذف الإشعار")}: ${notificationTitle(n)}`}
                            title={t("حذف الإشعار")}>
                            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" /></svg>
                          </button>
                        </div>
                        {notificationBody(n) && <p className="notif-body">{notificationBody(n)}</p>}
                        {needed && <p className="notif-needed">{needed}</p>}
                        <div className="notif-actions">
                          {view && (
                            <button type="button" className="btn btn-primary btn-sm" onClick={() => act(n)}>
                              {notificationActionLabel(n)}
                            </button>
                          )}
                          {!n.is_read && companyId && (
                            <button type="button" className="btn btn-secondary btn-sm"
                              onClick={() => markNotificationReadUx(companyId, n.id).then(load).catch(() => {})}>
                              {t("تعليم كمقروء")}
                            </button>
                          )}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              )}
          <button type="button" className="btn btn-secondary btn-sm notif-admin-btn" onClick={() => { closePanel(); onNavigate('adminboard') }}>
            {t("فتح لوحة الأدمن")}
          </button>
        </div>
      )}
    </div>
  )
}
