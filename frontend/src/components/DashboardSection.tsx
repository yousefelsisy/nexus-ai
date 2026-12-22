import { useEffect, useState } from 'react'
import { listEmployees } from '../api/employees'
import { listTasks, TaskPublic } from '../api/tasks'
import { getOfficePresence } from '../api/office'
import { adminBoard } from '../api/skills'
import { getCompanyBudget } from '../api/budgets'
import { t, tDynamic, formatDate } from '../i18n'
import { SkeletonCards } from './uiStates'
import { OnboardingWizard, ActivityFeed } from './Round4'
import { listProviders } from '../api/providers'

export function DashboardSection({ companyId, onNavigate }: { companyId: string; onNavigate: (v: string) => void }) {
  const [stats, setStats] = useState<{ employees: number; hasCeo: boolean; hasProvider: boolean; tasks: TaskPublic[]; approvals: number; admin: number; spent: number | null } | null>(null)
  useEffect(() => {
    Promise.allSettled([listEmployees(companyId), listTasks(companyId), getOfficePresence(companyId), adminBoard(), getCompanyBudget(companyId), listProviders()])
      .then(([e, tk, a, ab, b, pr]) => setStats({
        hasCeo: e.status === 'fulfilled' && e.value.some((x: any) => x.rank === 'ceo'),
        hasProvider: pr.status === 'fulfilled' && pr.value.length > 0,
        employees: e.status === 'fulfilled' ? e.value.length : 0,
        tasks: tk.status === 'fulfilled' ? tk.value : [],
        approvals: a.status === 'fulfilled' ? (a.value.summary?.pending_approvals ?? a.value.employees.filter(x => x.status === 'waiting_approval').length) : 0,
        admin: ab.status === 'fulfilled' ? ab.value.count : 0,
        spent: b.status === 'fulfilled' ? (b.value.current_month_costs_usd ?? null) : null,
      }))
  }, [companyId])
  if (!stats) return <><div className="section-header"><h2>{t("نظرة عامة")}</h2></div><SkeletonCards count={4} /></>
  const by = (s: string[]) => stats.tasks.filter(x => s.includes(x.status)).length
  const cards = [
    { label: t("الموظفون"), value: stats.employees, view: 'employees' },
    { label: t("مهام جارية"), value: by(['running', 'queued']), view: 'tasks' },
    { label: t("مهام مكتملة"), value: by(['completed']), view: 'tasks' },
    { label: t("موافقات معلقة"), value: stats.approvals, view: 'approvals' },
    { label: t("يحتاج ردك"), value: stats.admin, view: 'adminboard' },
    { label: t("المنفق هذا الشهر"), value: `$${(stats.spent ?? 0).toFixed(2)}`, view: 'budgets', isSpent: true },
  ]
  return (
    <>
      <div className="section-header"><h2>{t("نظرة عامة")}</h2>
        <div className="header-actions">
          <button className="btn btn-primary" onClick={() => onNavigate('tasks')}>{t("مهمة جديدة")}</button>
          <button className="btn" onClick={() => onNavigate('office')}>{t("افتح المكتب")}</button>
          <button className="btn" onClick={() => onNavigate('chat')}>{t("المحادثات")}</button>
        </div>
      </div>
      <OnboardingWizard hasCompany hasProvider={stats.hasProvider} hasCeo={stats.hasCeo} hasTask={stats.tasks.length > 0} onNavigate={onNavigate} />
      <div className="card-grid stat-grid">
        {cards.map((c, i) => (
          <button key={c.label} type="button" className="card stat-card" onClick={() => onNavigate(c.view)}>
            <span className="stat-value">{c.value}</span><span className="stat-label">{c.isSpent ? t("المنفق هذا الشهر") : c.label}</span>
          </button>
        ))}
      </div>
      <h3 className="subsection-title">{t("أحدث المهام")}</h3>
      {stats.tasks.length === 0
        ? <div className="empty-state" role="status"><p className="empty-state-title">{t("لا توجد مهام بعد")}</p><button className="btn btn-primary" onClick={() => onNavigate('tasks')}>{t("أنشئ أول مهمة")}</button></div>
        : <div className="card-grid">{stats.tasks.slice(0, 6).map(x => (
            <button key={x.id} type="button" className="card task-mini" onClick={() => onNavigate('tasks')}>
              <strong>{x.title}</strong>
              <span className="badge">{tDynamic(x.status)}</span>
              <small dir="auto">{formatDate(x.created_at)}</small>
            </button>))}</div>}
      <ActivityFeed tasks={stats.tasks} approvals={stats.approvals} />
    </>
  )
}
