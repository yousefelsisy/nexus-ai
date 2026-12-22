import { useEffect, useState } from 'react'
import { getOfficePresence, type PresenceItem } from '../api/office'
import { t } from '../i18n'

/**
 * Always-on team presence (Gather-style mini roster, honest AI states).
 * Data comes from the existing office presence endpoint — the same real
 * task/approval-derived state the 2D office renders. No new API.
 * "Waiting on you" employees are pinned first; clicking a chip jumps to
 * the page where that state is acted on.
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
  const [pendingApprovals, setPendingApprovals] = useState<number | null>(null)
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem('presenceStripCollapsed') === '1' } catch { return false }
  })

  useEffect(() => {
    let alive = true
    const load = () => getOfficePresence(companyId)
      .then(r => { if (alive) { setPeople(r.employees); setPendingApprovals(r.summary?.pending_approvals ?? null) } })
      .catch(() => { if (alive) setPeople(prev => prev ?? []) })
    load()
    const i = setInterval(load, 20000)
    return () => { alive = false; clearInterval(i) }
  }, [companyId])

  if (!people) return null
  const sorted = [...people].sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.name.localeCompare(b.name))
  // Same pending-approval count the dashboard card shows (backend summary),
  // not a locally derived employee count that could disagree with it.
  const waiting = pendingApprovals ?? people.filter(p => p.status === 'waiting_approval').length
  const working = people.filter(p => p.status === 'working').length

  const toggle = () => {
    const next = !collapsed
    setCollapsed(next)
    try { localStorage.setItem('presenceStripCollapsed', next ? '1' : '0') } catch { /* ignore */ }
  }

  return (
    <section className="presence-strip" aria-label={t("حضور الفريق")}>
      <div className="presence-head">
        <span className="presence-title">{t("حضور الفريق")}</span>
        {waiting > 0 && (
          <button type="button" className="presence-summary presence-summary-waiting" onClick={() => onNavigate('approvals')}>
            {t("ينتظر ردك")}: <bdi>{waiting}</bdi>
          </button>
        )}
        {working > 0 && <span className="presence-summary">{t("يعمل الآن")}: <bdi>{working}</bdi></span>}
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
      </div>
      {!collapsed && (sorted.length === 0 ? (
        <p className="presence-empty">{t("لا موظفين بعد — أضف أول موظف لترى حضور الفريق هنا.")}</p>
      ) : (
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
      ))}    </section>
  )
}
