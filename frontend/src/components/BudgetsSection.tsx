import { useEffect, useState } from 'react'
import { notify } from './Toasts'
import { getCompanyBudget, updateCompanyBudget, BudgetInfo } from '../api/budgets'
import { listTasks } from '../api/tasks'
import { t } from '../i18n'

export function BudgetsSection({ companyId }: { companyId: string }) {
  const [budget, setBudget] = useState<BudgetInfo | null>(null)
  const [value, setValue] = useState('')
  const [taskCosts, setTaskCosts] = useState<{ title: string; cost: number }[]>([])
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    try {
      setBudget(await getCompanyBudget(companyId))
      const tasks = await listTasks(companyId)
      setTaskCosts(tasks.filter((t) => t.cost_usd != null).map((t) => ({ title: t.title, cost: t.cost_usd as number })))
    } catch { setError(t("تعذر تحميل الميزانية")) }
  }
  useEffect(() => { load() }, [companyId])

  const save = async () => {
    const v = parseFloat(value)
    if (isNaN(v) || v < 0) return
    try { setBudget(await updateCompanyBudget(companyId, v)); setValue(''); notify('success', t("تم حفظ الميزانية")) }
    catch { setError(t("تعذر حفظ الميزانية")) }
  }

  const pct = budget ? Math.min(100, budget.budget_percent_used || 0) : 0
  return (
    <div>
      <h2>{t("الميزانية والتكاليف")}</h2>
      {error && <div className="error-message">{error}</div>}
      {budget && (
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="card" style={{ padding: 16 }}>
            <p>{t("الميزانية الشهرية:")}{budget.monthly_budget_usd != null ? `$${budget.monthly_budget_usd}` : t("غير محددة")}</p>
            <p>{t("المصروف هذا الشهر: $")}{budget.current_month_costs_usd.toFixed(4)}</p>
            <p>{t("إجمالي المصروف: $")}{budget.total_costs_usd.toFixed(4)}</p>
            <div style={{ height: 14, background: '#e5e7eb', borderRadius: 7, overflow: 'hidden', marginTop: 12 }}>
              <div style={{ width: `${pct}%`, height: '100%', background: pct >= 100 ? '#dc2626' : '#2563eb' }} />
            </div>
            <p style={{ marginTop: 8 }}>{pct.toFixed(1)}{t("٪ من الميزانية")}</p>
          </div>
          <div className="card" style={{ padding: 16, display: 'flex', gap: 12, alignItems: 'center' }}>
            <input type="number" min="0" step="0.01" placeholder={t("ميزانية شهرية بالدولار")}
              value={value} onChange={(e) => setValue(e.target.value)} />
            <button className="btn" onClick={save}>{t("حفظ")}</button>
          </div>
          <div className="card" style={{ padding: 16 }}>
            <h3>{t("تكلفة كل مهمة")}</h3>
            {taskCosts.length === 0 && <p>{t("لا توجد تكاليف مسجلة بعد.")}</p>}
            {taskCosts.map((t, i) => (
              <div key={i} style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0' }}>
                <span>{t.title}</span><span>${t.cost.toFixed(4)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
