import { useCallback, useEffect, useRef, useState } from 'react'
import type { PresenceItem } from '../api/office'
import {
  getSyncStatus, getWorkStatus, SYNC_EVENT, SYNC_STATUS_EVENT,
  type SyncStatus, type WorkStatusSummary,
} from '../api/ux'
import { t, formatNumber } from '../i18n'

/**
 * Live work-status strip (feature 4): who is working on what, what is
 * waiting on you, active tasks and unread notifications, from
 * GET /companies/{id}/work-status (same presence derivation as the
 * office). Refresh is driven by the device-sync stream (feature 14);
 * polling every 5s is only the fallback while the stream is down.
 * "Waiting on you" employees are pinned first; clicking a chip jumps
 * to the page where that state is acted on.
 */
const ORDER: Record<PresenceItem['status'], number> = {
  waiting_approval: 0,
  blocked: 1,
  waiting_input: 2,
  working: 3,
  idle: 4,
  paused: 5,
}

const STATE_LABEL: Record<PresenceItem['status'], string> = {
  waiting_approval: "ينتظر ردك",
  blocked: "متوقف",
  waiting_input: "ينتظر إدخالًا",
  working: "يعمل الآن",
  idle: "متاح",
  paused: "غير نشط",
}

function targetView(status: PresenceItem['status']): string {
  if (status === 'waiting_approval') return 'approvals'
  if (status === 'working' || status === 'blocked' || status === 'waiting_input') return 'tasks'
  return 'employees'
}

export function PresenceStrip({ companyId, onNavigate }: { companyId: string; onNavigate: (v: string) => void }) {
  const [people, setPeople] = useState<PresenceItem[] | null>(null)
  const [summary, setSummary] = useState<WorkStatusSummary | null>(null)
  const [syncStatus, setSyncStatus] = useState<SyncStatus>(() => getSyncStatus(companyId))
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem('presenceStripCollapsed') !== '0' } catch { return false }
  })
  const syncRef = useRef<SyncStatus>(getSyncStatus(companyId))
  const seqRef = useRef(0)

  const load = useCallback(() => {
    const seq = ++seqRef.current
    getWorkStatus(companyId)
      .then(r => {
        if (seqRef.current !== seq) return
        setPeople(r.employees); setSummary(r.summary)
      })
      .catch(() => { if (seqRef.current === seq) setPeople(prev => prev ?? []) })
  }, [companyId])

  useEffect(() => {
    // Company switch: never keep showing the previous company's
    // people/counts (or its sync state) while the new one loads.
    seqRef.current += 1
    setPeople(null)
    setSummary(null)
    const status = getSyncStatus(companyId)
    syncRef.current = status
    setSyncStatus(status)
    load()
    const onSync = (e: Event) => {
      if ((e as CustomEvent).detail?.companyId === companyId) load()
    }
    const onStatus = (e: Event) => {
      const d = (e as CustomEvent).detail
      if (d?.companyId === companyId) { syncRef.current = d.status; setSyncStatus(d.status) }
    }
    window.addEventListener(SYNC_EVENT, onSync)
    window.addEventListener(SYNC_STATUS_EVENT, onStatus)
    // Fallback poll only while SSE is not live.
    const i = setInterval(() => { if (syncRef.current !== 'live') load() }, 5000)
    return () => {
      window.removeEventListener(SYNC_EVENT, onSync)
      window.removeEventListener(SYNC_STATUS_EVENT, onStatus)
      clearInterval(i)
    }
  }, [companyId, load])

  if (!people) return null
  const sorted = [...people].sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.name.localeCompare(b.name))
  // Same pending-approval count the dashboard card shows (backend summary),
  // not a locally derived employee count that could disagree with it.
  const waiting = summary?.pending_approvals ?? people.filter(p => p.status === 'waiting_approval').length
  const working = summary?.working ?? people.filter(p => p.status === 'working').length
  const activeTasks = summary?.active_tasks ?? 0
  const unread = summary?.unread_notifications ?? 0

  const toggle = () => {
    const next = !collapsed
    setCollapsed(next)
    try { localStorage.setItem('presenceStripCollapsed', next ? '1' : '0') } catch { /* ignore */ }
  }

  const waitingPeople = people.filter(p => p.status === 'waiting_approval' || p.status === 'waiting_input').length
  const idle = people.filter(p => p.status === 'idle' || p.status === 'paused').length
  const initials = (name: string) => name.trim().split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase()

  return (
    <section className="presence-strip" data-tour="presence" aria-label={t("حالة العمل المباشرة")}>
      <div className="presence-head">
        <span className="presence-title">{t("الحضور")}</span>
        <button type="button" className="presence-pill presence-pill-working" onClick={() => onNavigate('tasks')}>
          <span className="presence-dot" aria-hidden="true" />
          <bdi>{formatNumber(working)}</bdi> {t("يعمل")}
        </button>
        <button type="button" className="presence-pill presence-pill-waiting" onClick={() => onNavigate('approvals')}>
          <span className="presence-dot" aria-hidden="true" />
          <bdi>{formatNumber(waitingPeople)}</bdi> {t("قيد الانتظار")}
        </button>
        <button type="button" className="presence-pill presence-pill-idle" onClick={() => onNavigate('employees')}>
          <span className="presence-dot" aria-hidden="true" />
          <bdi>{formatNumber(idle)}</bdi> {t("خامل")}
        </button>
        {waiting > 0 && (
          <button type="button" className="presence-summary presence-summary-waiting" onClick={() => onNavigate('approvals')}>
            {t("ينتظر ردك")}: <bdi>{formatNumber(waiting)}</bdi>
          </button>
        )}
        <span className="presence-right">
          {sorted.length > 0 && (
            <span className="avatar-stack" aria-hidden="true">
              {sorted.slice(0, 4).map(p => (
                <span key={p.employee_id} className={`avatar-stack-item presence-${p.status}`}>{initials(p.name)}</span>
              ))}
              {sorted.length > 4 && <span className="avatar-stack-item avatar-stack-more">+{sorted.length - 4}</span>}
            </span>
          )}
          <span className={`presence-sync sync-${syncStatus}`} role="status"
            title={syncStatus === 'live' ? t("مزامنة مباشرة بين أجهزتك") : t("المزامنة بالاستطلاع الدوري")}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6" /></svg>
            {syncStatus === 'live' ? t("مباشر") : syncStatus === 'polling' ? t("مزامنة دورية") : t("غير متصل")}
          </span>
          <button
            type="button"
            className="presence-toggle"
            onClick={toggle}
            aria-expanded={!collapsed}
            aria-label={collapsed ? t("إظهار شريط الحضور") : t("طي شريط الحضور")}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"
              style={{ transform: collapsed ? 'rotate(-90deg)' : undefined }}>
              <path d="M6 9l6 6 6-6" />
            </svg>
          </button>
        </span>
      </div>
      {sorted.length === 0 && (
        <p className="presence-empty">{t("لا موظفين بعد — أضف أول موظف لترى حضور الفريق هنا.")}</p>
      )}
      {!collapsed && sorted.length > 0 && (
        <>
          {(activeTasks > 0 || unread > 0) && (
            <div className="presence-subrow">
              {activeTasks > 0 && (
                <button type="button" className="presence-summary" onClick={() => onNavigate('tasks')}>
                  {t("مهام جارية")}: <bdi>{formatNumber(activeTasks)}</bdi>
                </button>
              )}
              {unread > 0 && (
                <button type="button" className="presence-summary" onClick={() => onNavigate('adminboard')}>
                  {t("إشعارات غير مقروءة")}: <bdi>{formatNumber(unread)}</bdi>
                </button>
              )}
            </div>
          )}
          <ul className="presence-list">
            {sorted.map(p => (
              <li key={p.employee_id}>
                <button
                  type="button"
                  className={`presence-chip presence-${p.status}`}
                  onClick={() => onNavigate(targetView(p.status))}
                  title={p.current_task ? `${p.name} — ${p.current_task.title}` : p.name}
                >
                  <span className="presence-avatar" aria-hidden="true">{p.name.trim().slice(0, 1)}</span>
                  <span className="presence-meta">
                    <span className="presence-name">{p.name}</span>
                    <span className="presence-state">
                      <span className="presence-dot" aria-hidden="true" />
                      {t(STATE_LABEL[p.status])}
                      {p.current_task && <span className="presence-task">· {p.current_task.title}</span>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
