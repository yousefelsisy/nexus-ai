import { useEffect, useRef, useState } from 'react'
import { notify } from './Toasts'
import { listApprovals, approveRequest, rejectRequest, ApprovalRequest } from '../api/approvals'
import { listTasks } from '../api/tasks'
import {t, tDynamic } from '../i18n'
import { EmptyState } from './uiStates'
import { FOCUS_EVENT, SYNC_EVENT } from '../api/ux'

export function ApprovalsSection({ companyId }: { companyId: string }) {
  const [items, setItems] = useState<ApprovalRequest[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [focusId, setFocusId] = useState<string | null>(null)
  const [taskTitles, setTaskTitles] = useState<Record<string, string>>({})

  const seqRef = useRef(0)
  const load = async () => {
    const seq = ++seqRef.current
    setLoading(true)
    try {
      const r = await listApprovals(companyId)
      if (seqRef.current === seq) { setItems(r); setError(null) }
      // Cards must say WHICH task is waiting: the approvals payload
      // only carries task_id, so resolve titles best-effort (a failed
      // lookup keeps the cards, just without the title line).
      if (r.some(a => a.task_id)) {
        listTasks(companyId)
          .then(tasks => {
            if (seqRef.current === seq) {
              setTaskTitles(Object.fromEntries(tasks.map(tk => [tk.id, tk.title])))
            }
          })
          .catch(() => { /* titles are decoration, decisions still work */ })
      }
    } catch {
      // Keep previous requests visible on a failed refetch.
      if (seqRef.current === seq) setError(t("تعذر تحميل طلبات الموافقة"))
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }
  useEffect(() => {
    // Company switch: clear the previous company's requests at once,
    // or A/R could act on a stale id under the new company.
    seqRef.current += 1
    setLoading(true)
    setItems([])
    setTaskTitles({})
    setFocusId(null)
    setError(null)
    load()
  }, [companyId])
  useEffect(() => {
    const onSync = (e: Event) => {
      if ((e as CustomEvent).detail?.companyId === companyId) load()
    }
    window.addEventListener(SYNC_EVENT, onSync)
    return () => window.removeEventListener(SYNC_EVENT, onSync)
  }, [companyId])
  useEffect(() => {
    const readFocus = () => {
      try {
        const focus = JSON.parse(sessionStorage.getItem('nexus-focus') || 'null')
        if (focus?.view === 'approvals' && focus.approval_id) {
          setFocusId(focus.approval_id)
          sessionStorage.removeItem('nexus-focus')
        }
      } catch { /* ignore */ }
    }
    readFocus()
    // Already standing on this page when a notification is clicked:
    // the mount read above would miss it without this wake-up.
    window.addEventListener(FOCUS_EVENT, readFocus)
    return () => window.removeEventListener(FOCUS_EVENT, readFocus)
  }, [])
  // Keyboard (feature 8): A approves / R rejects the first pending
  // request (or the notification-focused one) when not typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)) return
      // Never approve/reject behind an open modal/tour/palette.
      if (document.querySelector('.modal-overlay, .nx-modal-overlay, .palette-backdrop, .tour-card, .drawer-overlay')) return
      const first = items.find(a => a.id === focusId) || items[0]
      if (!first || busy) return
      if (e.key.toLowerCase() === 'a') { e.preventDefault(); act(first.id, 'approve') }
      if (e.key.toLowerCase() === 'r') { e.preventDefault(); act(first.id, 'reject') }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [items, busy, focusId])

  const headingRef = useRef<HTMLHeadingElement>(null)
  const act = async (id: string, kind: 'approve' | 'reject') => {
    setBusy(id)
    try {
      if (kind === 'approve') await approveRequest(companyId, id)
      else await rejectRequest(companyId, id, t("مرفوض من الواجهة"))
      await load()
      notify('success', t("تم تنفيذ القرار"))
      // The decided card unmounts; without this, keyboard focus
      // drops to <body> and the user loses their place. Land on the
      // next request's approve button, or the heading when done.
      requestAnimationFrame(() => {
        const next = document.querySelector<HTMLElement>('[data-approval-approve]')
        if (next) next.focus()
        else headingRef.current?.focus()
      })
    } catch { setError(t("تعذر تنفيذ الإجراء")) }
    finally { setBusy(null) }
  }

  return (
    <div>
      <div className="section-header"><h2 ref={headingRef} tabIndex={-1}>{t("طلبات الموافقة")}</h2></div>
      {items.length > 0 && <p className="muted ux-shortcut-hint"><kbd className="kbd">A</kbd> {t("اعتماد")} · <kbd className="kbd">R</kbd> {t("رفض")}</p>}
      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>
        </div>
      )}
      {loading && items.length === 0 && <p className="section-loading" role="status">{t("جاري التحميل...")}</p>}
      {items.length === 0 && !loading && !error && <EmptyState title={t("لا توجد طلبات موافقة معلّقة.")} hint={t("عندما يطلب موظف موافقتك على مهمة أو ميزانية، سيظهر الطلب هنا لتقرر.")} />}
      <div className="approvals-list">
        {items.map((a) => (
          <div key={a.id} className={`card${a.id === focusId ? ' ux-focused' : ''}`}>
            <div style={{ marginBottom: 8 }}>
              <strong>{a.approval_type === 'budget' ? t("موافقة ميزانية") : t("موافقة يدوية")}</strong>
            </div>
            {a.task_id && taskTitles[a.task_id] && (
              <p className="muted" style={{ marginBottom: 8 }}>{t("مهمة")}: {taskTitles[a.task_id]}</p>
            )}
            {a.reason && <p style={{ marginBottom: 12 }}>{tDynamic(a.reason)}</p>}
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <button className="btn" data-approval-approve disabled={busy === a.id} onClick={() => act(a.id, 'approve')}>{t("موافقة وتشغيل")}</button>
              <button className="btn btn-secondary" disabled={busy === a.id} onClick={() => act(a.id, 'reject')}>{t("رفض")}</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
