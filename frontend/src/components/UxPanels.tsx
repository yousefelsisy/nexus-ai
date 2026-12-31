// UX bundle panels: daily-report prompt/viewer (10), usage panel (12),
// plan-preview result (12). Data comes from api/ux.ts; provider quota
// and per-model/per-employee remaining are shown as unknown/shared
// exactly as the backend reports them — never as invented numbers.
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getDailyReport, getUsage,
  type DailyReport, type PlanPreview, type UsagePeriod, type UsageReport,
} from '../api/ux'
import { t, formatDate, formatNumber } from '../i18n'
import { friendlyError } from '../shared/errors'

const money = (v: number | null | undefined) =>
  v == null ? null : `$${v.toFixed(4)}`

export function QuotaNote() {
  return (
    <p className="ux-note">
      {t("حصة مزود الخدمة والرموز المتبقية عنده غير معروفة هنا؛ لا يعرضها المزود لهذا التطبيق. المعروض هو الاستخدام المسجل محليًا والميزانية المحلية فقط.")}
    </p>
  )
}

// ---------------------------------------------------------- daily report

// Once per user per day, not once per company: answering for one
// company must not re-ask for every other company the same day
// (real-use sweep 2026-12-29 11:54). The report button on the
// dashboard still opens any company's report any time.
function reportPromptKey(userId?: string | null) {
  return `nexus-daily-report-prompt:${userId || 'anon'}`
}

function reportAnsweredToday(userId?: string | null) {
  try {
    if (localStorage.getItem(reportPromptKey(userId)) === todayKey()) return true
    // Legacy per-company keys: an answer recorded before this change
    // still counts for today.
    const prefix = `nexus-daily-report-prompt:${userId || 'anon'}:`
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i)
      if (k && k.startsWith(prefix) && localStorage.getItem(k) === todayKey()) return true
    }
  } catch { /* ignore */ }
  return false
}

function todayKey(now = new Date()) {
  return `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`
}

/**
 * Once per day on open: "There is a report for last day. View it?"
 * Shown only after the report actually loaded; dismissing (or viewing)
 * marks today as answered for this user on this device.
 */
export function DailyReportPrompt({ companyId, userId }: { companyId: string; userId?: string | null }) {
  const [report, setReport] = useState<DailyReport | null>(null)
  const [open, setOpen] = useState(false)
  const [promptVisible, setPromptVisible] = useState(false)
  // Re-ask after local midnight when the app stays open overnight.
  const [dayTick, setDayTick] = useState(0)
  useEffect(() => {
    const now = new Date()
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 0, 0, 5)
    const timer = setTimeout(() => setDayTick(x => x + 1), Math.max(1000, midnight.getTime() - now.getTime()))
    return () => clearTimeout(timer)
  }, [dayTick])

  useEffect(() => {
    let alive = true
    setPromptVisible(false)
    setOpen(false)
    setReport(null)
    const answered = reportAnsweredToday(userId)
    if (answered) return
    getDailyReport(companyId)
      .then(r => {
        if (!alive) return
        // The user may have answered (Later/View) while this fetch
        // was in flight, or in another tab — never resurrect a
        // dismissed prompt.
        const answeredNow = reportAnsweredToday(userId)
        setReport(r)
        if (!answeredNow) setPromptVisible(true)
      })
      .catch(() => { /* no prompt when the report cannot load */ })
    return () => { alive = false }
  }, [companyId, userId, dayTick])

  const answer = () => {
    try { localStorage.setItem(reportPromptKey(userId), todayKey()) } catch { /* ignore */ }
    setPromptVisible(false)
  }

  if (!report) return null
  return (
    <>
      {promptVisible && (
        <div className="card ux-report-prompt" role="status">
          <div>
            <strong>{t("يوجد تقرير عن اليوم الماضي. هل تريد عرضه؟")}</strong>
            <p className="muted">
              <span dir="auto">{formatDate(report.date)}</span>
              <span aria-hidden="true"> · </span>{t("مهام مكتملة")}: {formatNumber(report.tasks.completed)}
              <span aria-hidden="true"> · </span>{t("مهام فاشلة")}: {formatNumber(report.tasks.failed)}
              <span aria-hidden="true"> · </span>{t("موافقات معلقة")}: {formatNumber(report.approvals.pending_now)}
            </p>
          </div>
          <div className="ux-actions">
            <button type="button" className="btn btn-primary" onClick={() => { answer(); setOpen(true) }}>
              {t("عرض التقرير")}
            </button>
            <button type="button" className="btn btn-secondary" onClick={answer}>
              {t("لاحقًا")}
            </button>
          </div>
        </div>
      )}
      {open && <DailyReportModal report={report} onClose={() => setOpen(false)} />}
    </>
  )
}

export function DailyReportModal({ report, onClose }: { report: DailyReport; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const stats: Array<[string, number]> = [
    [t("مهام أُنشئت"), report.tasks.created],
    [t("مهام بدأت"), report.tasks.started],
    [t("مهام مكتملة"), report.tasks.completed],
    [t("مهام فاشلة"), report.tasks.failed],
    [t("مهام ملغاة"), report.tasks.cancelled],
    [t("مهام مفتوحة الآن"), report.tasks.open_now],
    [t("موافقات طُلبت"), report.approvals.requested],
    [t("موافقات معلقة"), report.approvals.pending_now],
    [t("إشعارات وصلت"), report.notifications.received],
    [t("إشعارات غير مقروءة"), report.notifications.unread_now],
  ]
  return (
    <div className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label={t("تقرير اليوم الماضي")}>
      <div className="modal ux-modal" onClick={e => e.stopPropagation()}>
        <div className="ux-modal-head">
          <h3>{t("تقرير اليوم الماضي")} — <span dir="auto">{formatDate(report.date)}</span></h3>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label={t("إغلاق")}>×</button>
        </div>
        <div className="ux-stat-grid">
          {stats.map(([label, value]) => (
            <div key={label} className="ux-stat">
              <span className="ux-stat-value">{formatNumber(value)}</span>
              <span className="ux-stat-label">{label}</span>
            </div>
          ))}
          <div className="ux-stat">
            <span className="ux-stat-value">{formatNumber(report.usage.totals.total_tokens)}</span>
            <span className="ux-stat-label">{t("رموز مسجلة")}</span>
          </div>
          <div className="ux-stat">
            <span className="ux-stat-value" dir="ltr">{money(report.usage.totals.recorded_cost_usd)}</span>
            <span className="ux-stat-label">{t("تكلفة مسجلة")}</span>
          </div>
        </div>
        {report.employees.some(e => e.tasks_created || e.tasks_completed || e.tasks_failed) && (
          <>
            <h4>{t("نشاط الموظفين")}</h4>
            <div className="ux-table-wrap">
              <table className="ux-table">
                <thead><tr>
                  <th>{t("الموظف")}</th><th>{t("أُنشئت")}</th><th>{t("مكتملة")}</th>
                  <th>{t("فاشلة")}</th><th>{t("الرموز")}</th><th>{t("التكلفة")}</th>
                </tr></thead>
                <tbody>
                  {report.employees.map(e => (
                    <tr key={e.employee_id}>
                      <td>{e.name}</td>
                      <td>{formatNumber(e.tasks_created)}</td>
                      <td>{formatNumber(e.tasks_completed)}</td>
                      <td>{formatNumber(e.tasks_failed)}</td>
                      <td>{formatNumber(e.total_tokens)}</td>
                      <td dir="ltr">{money(e.recorded_cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        <QuotaNote />
      </div>
    </div>
  )
}

/** Button + modal so the report can be reopened any time (dashboard). */
export function DailyReportButton({ companyId }: { companyId: string }) {
  const [report, setReport] = useState<DailyReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const seqRef = useRef(0)
  // Never keep showing the previous company's report after a switch.
  useEffect(() => { seqRef.current += 1; setReport(null); setError(null) }, [companyId])
  const open = async () => {
    const seq = ++seqRef.current
    try {
      const r = await getDailyReport(companyId)
      if (seqRef.current === seq) { setReport(r); setError(null) }
    } catch (err) {
      if (seqRef.current === seq) setError(friendlyError(err, t("تعذر تحميل تقرير اليوم الماضي")))
    }
  }
  return (
    <>
      {/* Opens the report modal; it never downloaded a file, so the
          label must not promise an export (sweep 2026-12-31 06:54). */}
      <button type="button" className="btn btn-secondary" onClick={open}>{t("عرض التقرير")}</button>
      {error && <span className="form-error" role="alert">{error}</span>}
      {report && <DailyReportModal report={report} onClose={() => setReport(null)} />}
    </>
  )
}

// --------------------------------------------------------------- usage

const PERIODS: Array<{ id: UsagePeriod; label: string }> = [
  { id: 'last_day', label: "آخر يوم" },
  { id: 'last_7_days', label: "آخر 7 أيام" },
  { id: 'last_30_days', label: "آخر 30 يومًا" },
  { id: 'current_month', label: "الشهر الحالي" },
  { id: 'all_time', label: "كل الوقت" },
]

function RemainingCell({ shared }: { shared: number | null }) {
  // remaining_budget_usd is null per model/employee by design: the
  // only real remaining figure is the shared company budget.
  return (
    <span>
      {t("ميزانية الشركة المشتركة")}:<span> </span>
      {shared == null
        ? t("غير محددة")
        : <bdi dir="ltr" className="money">{money(shared)}</bdi>}
    </span>
  )
}

export function UsagePanel({ companyId }: { companyId: string }) {
  const [period, setPeriod] = useState<UsagePeriod>('last_30_days')
  const [usage, setUsage] = useState<UsageReport | null>(null)
  const [error, setError] = useState<string | null>(null)

  const seqRef = useRef(0)
  // Clear the previous company's numbers immediately on switch;
  // period changes keep the old table until the new one lands.
  useEffect(() => { seqRef.current += 1; setUsage(null); setError(null) }, [companyId])
  const load = useCallback(async () => {
    const seq = ++seqRef.current
    try {
      const r = await getUsage(companyId, period)
      // A slower earlier request (other period/company) must not
      // overwrite the current one.
      if (seqRef.current === seq) { setUsage(r); setError(null) }
    } catch (err) {
      if (seqRef.current === seq) setError(friendlyError(err, t("تعذر تحميل الاستخدام")))
    }
  }, [companyId, period])
  useEffect(() => { load() }, [load])

  return (
    <section className="card ux-panel" aria-label={t("الاستخدام والرموز المتبقية")}>
      <div className="ux-panel-head">
        <h3>{t("الاستخدام والرموز المتبقية")}</h3>
        <select value={period} onChange={e => setPeriod(e.target.value as UsagePeriod)} aria-label={t("الفترة")}>
          {PERIODS.map(p => <option key={p.id} value={p.id}>{t(p.label)}</option>)}
        </select>
      </div>
      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>
        </div>
      )}
      {!usage && !error && <p className="muted" role="status">{t("جاري التحميل...")}</p>}
      {usage && (
        <>
          <div className="ux-stat-grid">
            <div className="ux-stat">
              <span className="ux-stat-value">{formatNumber(usage.totals.total_tokens)}</span>
              <span className="ux-stat-label">{t("رموز مسجلة")}</span>
            </div>
            <div className="ux-stat">
              <span className="ux-stat-value">{formatNumber(usage.totals.prompt_tokens)}</span>
              <span className="ux-stat-label">{t("رموز الإدخال")}</span>
            </div>
            <div className="ux-stat">
              <span className="ux-stat-value">{formatNumber(usage.totals.completion_tokens)}</span>
              <span className="ux-stat-label">{t("رموز الإخراج")}</span>
            </div>
            <div className="ux-stat">
              <span className="ux-stat-value" dir="ltr">{money(usage.totals.recorded_cost_usd)}</span>
              <span className="ux-stat-label">
                {t("تكلفة مسجلة")}{usage.totals.cost_complete ? '' : ` (${t("غير مكتملة")})`}
              </span>
            </div>
            <div className="ux-stat">
              <span className="ux-stat-value" dir="ltr">
                {usage.budget.remaining_monthly_budget_usd == null
                  ? '—' : money(usage.budget.remaining_monthly_budget_usd)}
              </span>
              <span className="ux-stat-label">
                {t("المتبقي من ميزانية الشركة الشهرية")}
                {usage.budget.remaining_monthly_budget_usd == null && ` (${t("غير محددة")})`}
              </span>
            </div>
            <div className="ux-stat">
              <span className="ux-stat-value">{t("غير معروف")}</span>
              <span className="ux-stat-label">{t("المتبقي عند مزود الخدمة")}</span>
            </div>
          </div>

          <h4>{t("حسب الموديل")}</h4>
          {usage.by_model.length === 0
            ? <p className="muted">{t("لا استخدام مسجل بعد.")}</p>
            : (
              <div className="ux-table-wrap">
                <table className="ux-table">
                  <thead><tr>
                    <th>{t("الموديل")}</th><th>{t("الرموز")}</th><th>{t("التكلفة")}</th>
                    <th>{t("المتبقي")}</th>
                  </tr></thead>
                  <tbody>
                    {usage.by_model.map((row, i) => (
                      <tr key={`${row.provider_connection_id}-${row.model_id}-${i}`}>
                        <td>
                          <span dir="ltr">{row.model_id || t("غير معروف")}</span>
                          {row.provider_name && <small className="muted"> · {row.provider_name}</small>}
                          {!row.pricing_known && <small className="muted"> · {t("السعر غير معروف")}</small>}
                        </td>
                        <td>{formatNumber(row.total_tokens)}</td>
                        <td dir="ltr">{row.cost_complete ? money(row.recorded_cost_usd) : `${money(row.recorded_cost_usd)}*`}</td>
                        <td><RemainingCell shared={row.company_remaining_monthly_budget_usd} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

          <h4>{t("حسب الموظف")}</h4>
          {usage.by_employee.length === 0
            ? <p className="muted">{t("لا موظفين بعد.")}</p>
            : (
              <div className="ux-table-wrap">
                <table className="ux-table">
                  <thead><tr>
                    <th>{t("الموظف")}</th><th>{t("الموديل")}</th><th>{t("الرموز")}</th>
                    <th>{t("التكلفة")}</th><th>{t("المتبقي")}</th>
                  </tr></thead>
                  <tbody>
                    {usage.by_employee.map(row => (
                      <tr key={row.employee_id}>
                        <td>{row.name}</td>
                        <td><span dir="ltr">{row.current_model_id || '—'}</span></td>
                        <td>{formatNumber(row.total_tokens)}</td>
                        <td dir="ltr">{row.cost_complete ? money(row.recorded_cost_usd) : `${money(row.recorded_cost_usd)}*`}</td>
                        <td><RemainingCell shared={row.company_remaining_monthly_budget_usd} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          <p className="ux-note">
            {t("الأرقام من المهام المنتهية فقط؛ استخدام المحادثات والاجتماعات غير مسجل بالرموز ولا يدخل هنا.")}
            {usage.totals.cost_complete ? '' : ` * ${t("التكلفة غير مكتملة لأن سعر بعض الموديلات غير معروف محليًا.")}`}
          </p>
          <QuotaNote />
        </>
      )}
    </section>
  )
}

// ---------------------------------------------------------- plan preview

/**
 * Backend plan warnings/blockers/approval reasons are English
 * templates; rebuild the known ones from existing localized strings
 * instead of leaking English into every other locale. Unknown text
 * is shown as-is (it may be user content).
 */
export function localizePlanText(text: string): string {
  const step = /^Step (\d+): (.+)$/.exec(text)
  if (step) return `#${step[1]} · ${localizePlanText(step[2])}`
  const cap = /^estimated (\$[\d.]+) exceeds the employee per-task cap (\$[\d.]+)\.$/.exec(text)
  if (cap) return `${t("تكلفة متوقعة")}: ${cap[1]} > ${t("الميزانية")} ${cap[2]}`
  const status = /^employee is (inactive|archived)\.$/i.exec(text)
    || /^Employee is (inactive|archived) and cannot run tasks\.$/.exec(text)
  if (status) return `${t("الموظف")}: ${t(status[1] === 'archived' ? "مؤرشف" : "غير نشط")}`
  switch (text) {
    case 'no employee assigned.':
    case 'No employee assigned; model and cost are unknown.':
      return `${t("بلا موظف")} · ${t("الموديل")}: ${t("غير معروف")} · ${t("تكلفة متوقعة")}: ${t("غير معروف")}`
    case 'employee has no model assigned.':
    case 'Employee has no provider connection/model assigned.':
      return `${t("الموديل")}: ${t("غير معروف")}`
    case 'Model pricing is unknown locally; cost cannot be estimated (not $0).':
      return `${t("السعر غير معروف")} · ${t("تكلفة متوقعة")}: ${t("غير معروف")}`
    case 'Per-task cap cannot be checked while cost is unknown.':
      return `${t("الميزانية")} · ${t("تكلفة متوقعة")}: ${t("غير معروف")}`
    case 'Estimated cost would reach/exceed the company monthly budget; tasks would pause for budget approval.':
      return `${t("تكلفة متوقعة")} ≥ ${t("الميزانية الشهرية:")} · ${t("موافقة ميزانية")}`
    case 'Company budget impact cannot be fully checked while some model pricing is unknown.':
      return `${t("الميزانية")}: ${t("غير معروف")} · ${t("السعر غير معروف")}`
    default:
      return text
  }
}

export function PlanPreviewView({ preview }: { preview: PlanPreview }) {
  return (
    <div className="ux-plan" aria-label={t("معاينة الخطة")}>
      <div className="ux-stat-grid">
        <div className="ux-stat">
          <span className="ux-stat-value">{formatNumber(preview.totals.steps)}</span>
          <span className="ux-stat-label">{t("خطوات")}</span>
        </div>
        <div className="ux-stat">
          <span className="ux-stat-value">{formatNumber(preview.totals.prompt_tokens)}</span>
          <span className="ux-stat-label">{t("رموز إدخال متوقعة")}</span>
        </div>
        <div className="ux-stat">
          <span className="ux-stat-value">{formatNumber(preview.totals.completion_tokens)}</span>
          <span className="ux-stat-label">{t("رموز إخراج متوقعة")}</span>
        </div>
        <div className="ux-stat">
          <span className="ux-stat-value">{formatNumber(preview.totals.total_tokens)}</span>
          <span className="ux-stat-label">{t("إجمالي الرموز المتوقع")}</span>
        </div>
        <div className="ux-stat">
          <span className="ux-stat-value" dir="ltr">
            {preview.totals.estimated_cost_usd == null
              ? t("غير معروف") : money(preview.totals.estimated_cost_usd)}
          </span>
          <span className="ux-stat-label">{t("تكلفة متوقعة")}</span>
        </div>
        <div className="ux-stat">
          <span className="ux-stat-value" dir="ltr">
            {preview.budget.projected_remaining_monthly_budget_usd == null
              ? '—' : money(preview.budget.projected_remaining_monthly_budget_usd)}
          </span>
          <span className="ux-stat-label">{t("المتبقي المتوقع من الميزانية")}</span>
        </div>
      </div>

      <ol className="ux-plan-steps">
        {preview.steps.map(step => (
          <li key={step.index} className="ux-plan-step">
            <div className="ux-plan-step-head">
              <strong>{/^Step \d+$/.test(step.title) ? `${t("الخطوات")} ${step.title.slice(5)}` : step.title}</strong>
              <span className="badge">
                {formatNumber(step.estimate.total_tokens)} {t("رمز")}
              </span>
            </div>
            <p className="muted">
              {step.employee ? step.employee.name : t("بلا موظف")}
              {step.model_id && <> · <span dir="ltr">{step.model_id}</span></>}
              <span aria-hidden="true"> · </span>{t("إدخال")}: {formatNumber(step.estimate.prompt_tokens)}
              <span aria-hidden="true"> · </span>{t("إخراج")}: {formatNumber(step.estimate.completion_tokens)}
              <span aria-hidden="true"> · </span>{t("تكلفة متوقعة")}:<span> </span>
              {step.estimate.estimated_cost_usd == null
                ? t("غير معروف") : <bdi dir="ltr">{money(step.estimate.estimated_cost_usd)}</bdi>}
            </p>
            {step.warnings.length > 0 && (
              <ul className="ux-warnings">
                {step.warnings.map(w => <li key={w}>{localizePlanText(w)}</li>)}
              </ul>
            )}
          </li>
        ))}
      </ol>

      {preview.blockers.length > 0 && (
        <div className="error-message" role="alert">
          <strong>{t("لا يمكن التشغيل بعد:")}</strong>
          <ul className="ux-warnings">{preview.blockers.map(b => <li key={b}>{localizePlanText(b)}</li>)}</ul>
        </div>
      )}
      {preview.approval_required && (
        <div className="ux-approval-note" role="status">
          <strong>{t("ستحتاج هذه الخطة موافقتك قبل التشغيل.")}</strong>
          <ul className="ux-warnings">
            {preview.approval_reasons.map(r => <li key={r}>{localizePlanText(r)}</li>)}
          </ul>
        </div>
      )}
      <p className="ux-note">
        {t("هذا تقدير فقط ولم يُنشئ أو يشغّل شيئًا. رموز الإدخال تُقدَّر من عدد الحروف، ورموز الإخراج افتراض قابل للتعديل.")}
      </p>
      <QuotaNote />
    </div>
  )
}
