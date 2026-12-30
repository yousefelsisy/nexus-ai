import { useEffect, useRef, useState } from 'react'
import { listEmployees, type EmployeePublic } from '../api/employees'
import { listDepartments } from '../api/org'
import { listProjects, type ProjectPublic } from '../api/projects'
import { listTasks, TaskPublic } from '../api/tasks'
import { getOfficePresence } from '../api/office'
import { adminBoard } from '../api/skills'
import { getCompanyBudget } from '../api/budgets'
import { t, tDynamic, formatDate, formatNumber } from '../i18n'
import { SkeletonCards } from './uiStates'
import { OnboardingWizard } from './Round4'
import { listProviders } from '../api/providers'
import { DailyReportButton } from './UxPanels'
import { applyOrder, useUiPrefs } from '../shared/uxPrefs'
import { requestNewTask } from '../shared/newTask'

interface DashStats {
  employees: EmployeePublic[]
  departments: number
  projects: ProjectPublic[]
  hasCeo: boolean
  hasProvider: boolean
  tasks: TaskPublic[]
  approvals: number
  working: number
  waiting: number
  admin: number
  spent: number | null
}

const initials = (name: string) =>
  name.trim().split(/\s+/).slice(0, 2).map((w) => [...w][0]).join('').toUpperCase() || '?'

function durationLabel(task: TaskPublic): string {
  if (!task.started_at || !task.finished_at) return '—'
  const ms = +new Date(task.finished_at) - +new Date(task.started_at)
  if (!Number.isFinite(ms) || ms < 0) return '—'
  const s = Math.round(ms / 1000)
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`
}

export function DashboardSection({ companyId, onNavigate, userId }: { companyId: string; onNavigate: (v: string) => void; userId?: string }) {
  const [prefs] = useUiPrefs(userId)
  const [stats, setStats] = useState<DashStats | null>(null)
  const [loadError, setLoadError] = useState('')
  const [reloadTick, setReloadTick] = useState(0)
  const statsCompanyRef = useRef<string | null>(null)
  useEffect(() => {
    let alive = true
    // Company switch clears; a same-company retry keeps the previous
    // figures on screen instead of flashing skeletons/zeros.
    setStats(prev => (statsCompanyRef.current === companyId ? prev : null))
    statsCompanyRef.current = companyId
    Promise.allSettled([
      listEmployees(companyId), listTasks(companyId), getOfficePresence(companyId),
      adminBoard(companyId), getCompanyBudget(companyId), listProviders(),
      listProjects(undefined, companyId), listDepartments(companyId),
    ]).then(([e, tk, a, ab, b, pr, pj, dp]) => {
      if (!alive) return
      const failed = [e, tk, a, ab, b, pr, pj, dp].some(r => r.status === 'rejected')
      setLoadError(failed ? t("تعذر تحميل بعض بيانات النظرة العامة") : '')
      // A failed slice keeps the previous figure (same company)
      // instead of flashing a false zero; first load has no previous.
      setStats(prev => {
        const keep = statsCompanyRef.current === companyId ? prev : null
        const employees = e.status === 'fulfilled' ? e.value : (keep?.employees ?? [])
        const presence = a.status === 'fulfilled' ? a.value : null
        return {
          employees,
          departments: dp.status === 'fulfilled' ? dp.value.length : (keep?.departments ?? 0),
          projects: pj.status === 'fulfilled' ? pj.value : (keep?.projects ?? []),
          hasCeo: employees.some((x) => x.rank === 'ceo'),
          hasProvider: pr.status === 'fulfilled' ? pr.value.length > 0 : (keep?.hasProvider ?? false),
          tasks: tk.status === 'fulfilled' ? tk.value : (keep?.tasks ?? []),
          approvals: presence
            ? (presence.summary?.pending_approvals
              ?? presence.employees.filter((x) => x.status === 'waiting_approval').length)
            : (keep?.approvals ?? 0),
          working: presence
            ? (presence.summary?.working ?? presence.employees.filter((x) => x.status === 'working').length)
            : (keep?.working ?? 0),
          waiting: presence
            ? presence.employees.filter((x) => x.status === 'waiting_approval' || x.status === 'waiting_input').length
            : (keep?.waiting ?? 0),
          admin: ab.status === 'fulfilled' ? ab.value.count : (keep?.admin ?? 0),
          spent: b.status === 'fulfilled' ? (b.value.current_month_costs_usd ?? null) : (keep?.spent ?? null),
        }
      })
    })
    return () => { alive = false }
  }, [companyId, reloadTick])

  if (!stats) {
    return (
      <>
        <div className="section-header overview-header"><div><h2>{t("نظرة عامة")}</h2></div></div>
        {loadError ? (
          <div className="error-message error-state" role="alert">
            <span>{loadError}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setReloadTick(x => x + 1)}>{t("إعادة المحاولة")}</button>
          </div>
        ) : <SkeletonCards count={4} />}
      </>
    )
  }

  const by = (s: string[]) => stats.tasks.filter((x) => s.includes(x.status)).length
  const today = new Date().toDateString()
  const doneToday = stats.tasks.filter(
    (x) => x.status === 'completed' && x.finished_at
      && new Date(x.finished_at).toDateString() === today).length
  const plannedToday = stats.tasks.filter(
    (x) => new Date(x.created_at).toDateString() === today
      || (x.finished_at && new Date(x.finished_at).toDateString() === today)).length
  const activeProjects = stats.projects.filter(
    (p) => p.status === 'active' || p.status === 'unfinished')
  const employeeName = (id: string) => stats.employees.find((e) => e.id === id)?.name || '—'
  const recent = [...stats.tasks]
    .sort((a, b) => +new Date(b.updated_at || b.created_at) - +new Date(a.updated_at || a.created_at))

  const allCards = [
    {
      id: 'employees', label: t("موظفون نشطون"), value: formatNumber(stats.employees.length),
      sub: `${formatNumber(stats.working)} ${t("يعمل")} · ${formatNumber(stats.waiting)} ${t("قيد الانتظار")}`,
      view: 'employees', tone: 'amber',
    },
    {
      id: 'projects', label: t("مشاريع جارية"), value: formatNumber(activeProjects.length),
      sub: `${formatNumber(stats.projects.length)} ${t("المشاريع")}`, view: 'projects', tone: 'sand',
    },
    {
      id: 'completed', label: t("مهام اكتملت اليوم"), value: formatNumber(doneToday),
      sub: plannedToday > 0 ? t("من {0} مخططة", { 0: plannedToday }) : `${t("مهام مكتملة")}: ${formatNumber(by(['completed']))}`,
      view: 'tasks', tone: 'green',
    },
    {
      id: 'spent', label: t("المنفق هذا الشهر"), value: stats.spent == null ? '—' : `$${stats.spent.toFixed(2)}`,
      sub: t("الميزانية"), view: 'budgets', tone: 'teal',
    },
    {
      id: 'running', label: t("مهام جارية"), value: formatNumber(by(['running', 'queued'])),
      sub: t("المهام"), view: 'tasks', tone: 'teal',
    },
    {
      id: 'approvals', label: t("موافقات معلقة"), value: formatNumber(stats.approvals),
      sub: t("الموافقات"), view: 'approvals', tone: 'amber',
    },
    {
      id: 'admin', label: t("يحتاج ردك"), value: formatNumber(stats.admin),
      sub: t("لوحة الأدمن"), view: 'adminboard', tone: 'sand',
    },
  ]
  const cards = applyOrder(allCards.filter((c) => !prefs.hiddenCards.includes(c.id)), prefs.cardOrder)

  return (
    <div className="overview">
      {loadError && (
        <div className="error-message error-state" role="alert">
          <span>{loadError}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setReloadTick(x => x + 1)}>{t("إعادة المحاولة")}</button>
        </div>
      )}
      <div className="section-header overview-header">
        <div>
          <h2>{t("نظرة عامة")}</h2>
          <p className="overview-subtitle">
            {stats.employees.length === 1 && stats.departments === 1
              ? t("{0} موظف ذكاء اصطناعي واحد عبر {1} قسم واحد. كل سجل وتشغيل وملف يبقى على هذا الجهاز.",
                  { 0: stats.employees.length, 1: stats.departments })
              : stats.employees.length === 1
                ? t("{0} موظف ذكاء اصطناعي واحد عبر {1} قسم. كل سجل وتشغيل وملف يبقى على هذا الجهاز.",
                    { 0: stats.employees.length, 1: stats.departments })
                : stats.departments === 1
                  ? t("{0} موظف ذكاء اصطناعي عبر {1} قسم واحد. كل سجل وتشغيل وملف يبقى على هذا الجهاز.",
                      { 0: stats.employees.length, 1: stats.departments })
                  : t("{0} موظف ذكاء اصطناعي عبر {1} قسم. كل سجل وتشغيل وملف يبقى على هذا الجهاز.",
                      { 0: stats.employees.length, 1: stats.departments })}
          </p>
        </div>
        <div className="header-actions">
          <DailyReportButton companyId={companyId} />
          <button className="btn btn-primary" onClick={() => onNavigate('projects')}>
            + {t("مشروع جديد")}
          </button>
        </div>
      </div>

      <OnboardingWizard hasCompany hasProvider={stats.hasProvider} hasCeo={stats.hasCeo}
        hasTask={stats.tasks.length > 0} onNavigate={onNavigate} />

      <div className="card-grid stat-grid">
        {cards.map((c) => (
          <button key={c.id} type="button" className="card stat-card" onClick={() => onNavigate(c.view)}>
            <span className="stat-card-top">
              <span className={`stat-icon stat-icon-${c.tone}`} aria-hidden="true">
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  {c.id === 'employees' && <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.8-3.2 3.4-5 6.5-5s5.7 1.8 6.5 5M16 5.2a3.5 3.5 0 0 1 0 5.9M17.5 15.3c2 .6 3.4 2.1 4 4.7" /></>}
                  {c.id === 'projects' && <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />}
                  {c.id === 'completed' && <path d="M20 6 9 17l-5-5" />}
                  {c.id === 'spent' && <path d="M13 2 4.5 13.5H11L9.5 22 19 10h-6.5z" />}
                  {c.id === 'running' && <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>}
                  {(c.id === 'approvals' || c.id === 'admin') && <><path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.7 21a2 2 0 0 1-3.4 0" /></>}
                </svg>
              </span>
              <span className="stat-label">{c.label}</span>
            </span>
            <span className="stat-value">{c.value}</span>
            <span className="stat-sub">{c.sub}</span>
          </button>
        ))}
      </div>

      <div className="overview-grid">
        <section className="card overview-panel" aria-label={t("المشاريع النشطة")}>
          <div className="overview-panel-head">
            <div>
              <h3>{t("المشاريع النشطة")}</h3>
              <small>{formatNumber(activeProjects.length)} {t("مفتوح")}</small>
            </div>
            <button type="button" className="link-button" onClick={() => onNavigate('projects')}>
              {t("عرض الكل")} ↗
            </button>
          </div>
          {activeProjects.length === 0 ? (
            <div className="overview-empty">
              <p>{t("لا توجد مشاريع بعد. أضف أول مشروع من النموذج بالأعلى.")}</p>
              <button className="btn btn-primary" onClick={() => onNavigate('projects')}>
                + {t("مشروع جديد")}
              </button>
            </div>
          ) : (
            <ul className="overview-rows">
              {activeProjects.slice(0, 4).map((p) => (
                <li key={p.id}>
                  <button type="button" className="overview-row" onClick={() => onNavigate('projects')}>
                    <span className="overview-row-main">
                      <strong>{p.name}</strong>
                      <small>{p.description || `${t("آخر تحديث")} · ${formatDate(p.updated_at)}`}</small>
                    </span>
                    <span className={`status-pill ${p.status === 'active' ? 'pill-live' : 'pill-waiting'}`}>
                      <span className="presence-dot" aria-hidden="true" />
                      {p.status === 'active' ? tDynamic('active') : t("غير مكتمل")}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="overview-panel-foot" onClick={() => onNavigate('projects')}>
            <span>{t("كل المشاريع")} · {formatNumber(stats.projects.length)}</span>
            <span aria-hidden="true">›</span>
          </button>
        </section>

        <section className="card overview-panel" aria-label={t("النشاط")}>
          <div className="overview-panel-head">
            <div>
              <h3>{t("النشاط")}</h3>
              <small>{t("اليوم")}</small>
            </div>
          </div>
          {recent.length === 0 && stats.approvals === 0 ? (
            <div className="overview-empty"><p>{t("لا توجد مهام بعد")}</p></div>
          ) : (
            <ul className="activity-list">
              {stats.approvals > 0 && (
                <li>
                  <button type="button" className="activity-row" onClick={() => onNavigate('approvals')}>
                    <span className="activity-avatar activity-avatar-warn" aria-hidden="true">!</span>
                    <span className="overview-row-main">
                      <span>{t("موافقات معلقة")}: {formatNumber(stats.approvals)}</span>
                      <small>{t("ينتظر ردك")}</small>
                    </span>
                  </button>
                </li>
              )}
              {recent.slice(0, 4).map((task) => (
                <li key={task.id}>
                  <button type="button" className="activity-row" onClick={() => onNavigate('tasks')}>
                    <span className="activity-avatar" aria-hidden="true">{initials(employeeName(task.employee_id))}</span>
                    <span className="overview-row-main">
                      <span>{employeeName(task.employee_id)} · {task.title}</span>
                      <small>{tDynamic(task.status)} · {formatDate(task.updated_at || task.created_at)}</small>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="overview-panel-foot" onClick={() => onNavigate('tasks')}>
            <span>{t("كل النشاط")}</span>
            <span aria-hidden="true">›</span>
          </button>
        </section>

        <section className="card overview-panel" aria-label={t("أحدث التشغيلات")}>
          <div className="overview-panel-head">
            <div>
              <h3>{t("أحدث التشغيلات")}</h3>
              <small>{t("آخر 24 ساعة")}</small>
            </div>
            <button type="button" className="btn btn-secondary btn-sm"
              onClick={() => { onNavigate('tasks'); requestNewTask() }}>
              + {t("مهمة جديدة")}
            </button>
          </div>
          {recent.length === 0 ? (
            <div className="overview-empty">
              <p>{t("لا توجد مهام بعد")}</p>
              <button className="btn btn-primary" onClick={() => onNavigate('tasks')}>
                {t("أنشئ أول مهمة")}
              </button>
            </div>
          ) : (
            <div className="runs-table-wrap">
              <table className="runs-table">
                <thead>
                  <tr>
                    <th>{t("مهمة")}</th>
                    <th>{t("الموظف")}</th>
                    <th>{t("المدة")}</th>
                    <th>{t("الحالة")}</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.slice(0, 5).map((task) => (
                    <tr key={task.id} onClick={() => onNavigate('tasks')}>
                      <td><strong>{task.title}</strong></td>
                      <td>{employeeName(task.employee_id)}</td>
                      <td dir="ltr">{durationLabel(task)}</td>
                      <td>
                        <span className={`status-pill pill-${task.status}`}>
                          <span className="presence-dot" aria-hidden="true" />
                          {tDynamic(task.status)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card overview-panel" aria-label={t("اليوم")}>
          <div className="overview-panel-head">
            <div>
              <h3>{t("اليوم")}</h3>
              <small>{formatDate(new Date())}</small>
            </div>
          </div>
          <dl className="today-rows">
            <div><dt>{t("مهام جارية")}</dt><dd>{formatNumber(by(['running']))}</dd></div>
            <div><dt>{t("في الانتظار")}</dt><dd>{formatNumber(by(['queued']))}</dd></div>
            <div><dt>{t("موافقات معلقة")}</dt><dd>{formatNumber(stats.approvals)}</dd></div>
            <div><dt>{t("تشغيلات اليوم")}</dt><dd>{formatNumber(plannedToday)}</dd></div>
            <div><dt>{t("فاشلة")}</dt><dd>{formatNumber(by(['failed']))}</dd></div>
          </dl>
          <button type="button" className="btn btn-secondary today-board-btn" onClick={() => onNavigate('boards')}>
            {t("فتح لوحة المهام")}
          </button>
          <button type="button" className="btn btn-ghost today-board-btn" onClick={() => onNavigate('office2d')}>
            {t("افتح المكتب")}
          </button>
        </section>
      </div>
    </div>
  )
}
