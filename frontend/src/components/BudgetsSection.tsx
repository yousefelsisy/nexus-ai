import { useEffect, useRef, useState } from 'react'
import { notify, undoableEdit } from './Toasts'
import { UsagePanel } from './UxPanels'
import { getCompanyBudget, updateCompanyBudget, BudgetInfo } from '../api/budgets'
import { listTasks } from '../api/tasks'
import { t } from '../i18n'

export function BudgetsSection({ companyId }: { companyId: string }) {
  const [budget, setBudget] = useState<BudgetInfo | null>(null)
  const [value, setValue] = useState('')
  const [taskCosts, setTaskCosts] = useState<{ title: string; cost: number }[]>([])
  const [error, setError] = useState<string | null>(null)

  const seqRef = useRef(0)
  // Latest budget value this section saved, so an Undo click cannot
  // clobber a newer save made after the toast appeared.
  const lastSavedRef = useRef<{ companyId: string; value: number } | null>(null)
  const load = async () => {
    const seq = ++seqRef.current
    try {
      const b = await getCompanyBudget(companyId)
      if (seqRef.current !== seq) return
      setBudget(b)
      const tasks = await listTasks(companyId)
      if (seqRef.current === seq) {
        setTaskCosts(tasks.filter((t) => t.cost_usd != null).map((t) => ({ title: t.title, cost: t.cost_usd as number })))
      }
    } catch { if (seqRef.current === seq) setError(t("تعذر تحميل الميزانية")) }
  }
  useEffect(() => {
    seqRef.current += 1
    setBudget(null)
    setTaskCosts([])
    setValue('')
    setError(null)
    load()
  }, [companyId])

  const save = async () => {
    const v = parseFloat(value)
    if (isNaN(v) || v < 0) { setError(t("املأ جميع الحقول المطلوبة")); return }
    const previous = budget?.monthly_budget_usd
    const savedCompanyId = companyId
    try {
      const updated = await updateCompanyBudget(savedCompanyId, v)
      lastSavedRef.current = { companyId: savedCompanyId, value: v }
      if (companyId === savedCompanyId) { setBudget(updated); setValue(''); setError(null) }
      if (previous != null && previous !== v) {
        // Undoable edit (feature 5): revert through the same API, but
        // only if this save is still the latest one for that company.
        undoableEdit(t("تم حفظ الميزانية"), async () => {
          const last = lastSavedRef.current
          if (!last || last.companyId !== savedCompanyId || last.value !== v) {
            throw new Error('superseded')
          }
          const reverted = await updateCompanyBudget(savedCompanyId, previous)
          lastSavedRef.current = { companyId: savedCompanyId, value: previous }
          if (companyId === savedCompanyId) setBudget(reverted)
        })
      } else {
        notify('success', t("تم حفظ الميزانية"))
      }
    }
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
            <div className="budget-row"><span>{t("الميزانية الشهرية:")}</span>{budget.monthly_budget_usd != null ? <bdi dir="ltr" className="money">${budget.monthly_budget_usd}</bdi> : <span>{t("غير محددة")}</span>}</div>
            <div className="budget-row"><span>{t("المصروف هذا الشهر:")}</span><bdi dir="ltr" className="money">${budget.current_month_costs_usd.toFixed(2)}</bdi></div>
            <div className="budget-row"><span>{t("إجمالي المصروف:")}</span><bdi dir="ltr" className="money">${budget.total_costs_usd.toFixed(2)}</bdi></div>
            {budget.monthly_budget_usd != null && <>
            <div style={{ height: 14, background: '#e5e7eb', borderRadius: 7, overflow: 'hidden', marginTop: 12 }}>
              <div style={{ width: `${pct}%`, height: '100%', background: pct >= 100 ? '#dc2626' : '#2563eb' }} />
            </div>
            <p style={{ marginTop: 8 }}><bdi dir="ltr">{pct.toFixed(1)}%</bdi> {t("من الميزانية")}</p></>}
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
                <span>{t.title}</span><bdi dir="ltr" className="money">${t.cost.toFixed(4)}</bdi>
              </div>
            ))}
          </div>
        </div>
      )}
      <UsagePanel companyId={companyId} />
    </div>
  )
}
