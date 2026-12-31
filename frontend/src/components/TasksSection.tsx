import { useState, useEffect, useRef } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import { requestCountsRefresh } from '../shared/countsRefresh'
import {
  listTasks,
  createTask,
  runTask,
  TaskPublic,
} from '../api/tasks'
import { listEmployees, EmployeePublic } from '../api/employees'
import { t, formatDateTime } from '../i18n'
import { SkeletonCards, EmptyState } from './uiStates'
import { TaskDrawer, ErrorState } from './Round4'
import { FOCUS_EVENT, planPreview, type PlanPreview } from '../api/ux'
import { NEW_TASK_EVENT, consumeNewTaskRequest } from '../shared/newTask'
import { PlanPreviewView } from './UxPanels'
import { draftKey, useDraftState } from '../shared/drafts'

interface TasksSectionProps {
  companyId: string
  userId?: string | null
}

interface TaskDraft { title: string; prompt: string; employeeId: string; requiresApproval: boolean }

export function TasksSection({ companyId, userId }: TasksSectionProps) {
  const [tasks, setTasks] = useState<TaskPublic[]>([])
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const createToggleRef = useRef<HTMLButtonElement>(null)
  const closeCreateForm = () => { setShowCreateForm(false); createToggleRef.current?.focus() }
  // Autosave draft (feature 6): restored per company+user, cleared on
  // successful create or explicit discard.
  const [draft, setDraft, draftMeta] = useDraftState<TaskDraft>(
    draftKey('task-create', companyId, userId),
    { title: '', prompt: '', employeeId: '', requiresApproval: false },
  )
  const newTitle = draft.title
  const newPrompt = draft.prompt
  const selectedEmployeeId = draft.employeeId
  const setNewTitle = (title: string) => setDraft(d => ({ ...d, title }))
  const setNewPrompt = (prompt: string) => setDraft(d => ({ ...d, prompt }))
  const setSelectedEmployeeId = (employeeId: string) => setDraft(d => ({ ...d, employeeId }))
  const titleRef = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<PlanPreview | null>(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [expectedTokens, setExpectedTokens] = useState('2000')
  const expectedTokensValue = Math.min(200000, Math.max(0, Number(expectedTokens) || 0))
  const [runPreview, setRunPreview] = useState<{ task: TaskPublic; preview: PlanPreview } | null>(null)
  // Escape closes the plan-preview dialog, like the other modals
  // (sweep 2026-12-28: it was the one dialog Esc did nothing on).
  useEffect(() => {
    if (!runPreview) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setRunPreview(null) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [runPreview])
  const [detail, setDetail] = useState<TaskPublic | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [submitting, setSubmitting] = useState(false)
  const requiresApproval = draft.requiresApproval
  const setRequiresApproval = (v: boolean) => setDraft(d => ({ ...d, requiresApproval: v }))

  const seqRef = useRef(0)
  const employeesSeqRef = useRef(0)
  const [hasLoaded, setHasLoaded] = useState(false)
  useEffect(() => {
    // Company switch: drop the previous company's tasks/preview at
    // once — a stale preview or Run button must never act under the
    // new company.
    seqRef.current += 1
    employeesSeqRef.current += 1
    setHasLoaded(false)
    setTasks([])
    setEmployees([])
    setPreview(null)
    setRunPreview(null)
    setDetail(null)
    setFormError(null)
    setError(null)
    loadTasks()
    loadEmployees()
  }, [companyId])

  const loadTasks = async () => {
    const seq = ++seqRef.current
    try {
      setLoading(true)
      const data = await listTasks(companyId)
      if (seqRef.current !== seq) return
      setTasks(data)
      setError(null)
      setHasLoaded(true)
    } catch (err) {
      if (seqRef.current === seq) {
        setError(friendlyError(err, t("فشل تحميل المهام")))
        setHasLoaded(true)
      }
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }

  const loadEmployees = async () => {
    // Own sequence: a tasks refetch must not invalidate an in-flight
    // employees fetch (that left the assignee picker empty).
    const seq = ++employeesSeqRef.current
    const forCompany = companyId
    try {
      const data = await listEmployees(forCompany)
      if (employeesSeqRef.current === seq) setEmployees(data)
    } catch {
      // Keep previous employees; the tasks error banner covers outages.
    }
  }

  // Editing the draft invalidates any plan preview computed from the
  // old text/employee/token assumption.
  useEffect(() => { setPreview(null) }, [newTitle, newPrompt, selectedEmployeeId, expectedTokens])
  const draftSnapshotRef = useRef({ newTitle, newPrompt, selectedEmployeeId, expectedTokens })
  draftSnapshotRef.current = { newTitle, newPrompt, selectedEmployeeId, expectedTokens }

  const handleCreateTask = async () => {
    if (submitting) return
    if (!newTitle.trim() || !newPrompt.trim() || !selectedEmployeeId) { setFormError(t("املأ العنوان والتوجيه واختر موظفًا")); document.getElementById(!newTitle.trim() ? 'task-title' : !newPrompt.trim() ? 'task-prompt' : 'task-employee')?.focus(); return }
    setFormError(null)
    setSubmitting(true)
    try {
      const task = await createTask(companyId, newTitle, newPrompt, selectedEmployeeId, requiresApproval)
      requestCountsRefresh()
      notify('success', t("تم إنشاء المهمة"))
      setTasks(prev => [...prev, task])
      draftMeta.discard()
      setPreview(null)
      setShowCreateForm(false)
      requestAnimationFrame(() => createToggleRef.current?.focus())
    } catch (err) {
      setError(friendlyError(err, t("فشل إنشاء المهمة")))
    } finally { setSubmitting(false) }
  }

  const executeRun = async (taskId: string) => {
    try {
      const updatedTask = await runTask(companyId, taskId)
      notify('info', t("بدأ تنفيذ المهمة"))
      setTasks(prev => prev.map(t => t.id === taskId ? updatedTask : t))
    } catch (err) {
      setError(friendlyError(err, t("فشل تنفيذ المهمة")))
    }
  }

  // Plan preview before a task run (feature 12): estimate first,
  // run only on explicit confirmation. If the preview itself fails,
  // say so and still let the user choose — never silently run.
  const previewSeqRef = useRef(0)
  const handleRunTask = async (taskId: string) => {
    const task = tasks.find(x => x.id === taskId)
    if (!task) return
    const seq = ++previewSeqRef.current
    try {
      const result = await planPreview(companyId, {
        title: task.title,
        goal: task.prompt,
        employee_ids: task.employee_id ? [task.employee_id] : [],
        expected_completion_tokens_per_step: expectedTokensValue,
      })
      // A slower preview for another task/company must not replace
      // the one the user asked for last.
      if (previewSeqRef.current === seq) setRunPreview({ task, preview: result })
    } catch (err) {
      if (previewSeqRef.current === seq) setError(friendlyError(err, t("تعذر إنشاء معاينة الخطة")))
    }
  }

  const handlePreviewPlan = async () => {
    if (!newPrompt.trim()) { setFormError(t("املأ العنوان والتوجيه واختر موظفًا")); document.getElementById('task-prompt')?.focus(); return }
    const seq = ++previewSeqRef.current
    const snapshot = { newTitle, newPrompt, selectedEmployeeId, expectedTokens }
    setPreviewBusy(true)
    setFormError(null)
    try {
      const result = await planPreview(companyId, {
        title: newTitle.trim() || undefined,
        goal: newPrompt.trim(),
        employee_ids: selectedEmployeeId ? [selectedEmployeeId] : [],
        expected_completion_tokens_per_step: expectedTokensValue,
      })
      // Discard if the draft changed while the preview was loading:
      // the estimate no longer describes what is in the form.
      const current = draftSnapshotRef.current
      if (previewSeqRef.current === seq
        && snapshot.newTitle === current.newTitle && snapshot.newPrompt === current.newPrompt
        && snapshot.selectedEmployeeId === current.selectedEmployeeId
        && snapshot.expectedTokens === current.expectedTokens) {
        setPreview(result)
      }
    } catch (err) {
      if (previewSeqRef.current === seq) setFormError(friendlyError(err, t("تعذر إنشاء معاينة الخطة")))
    } finally { if (previewSeqRef.current === seq) setPreviewBusy(false) }
  }

  // Alt+N / dashboard "new task": open the form and focus the title.
  // The intent is also stashed, because this section is lazy-loaded
  // and a bare event can fire before it mounts.
  useEffect(() => {
    const onNew = () => {
      consumeNewTaskRequest()
      setShowCreateForm(true)
      setTimeout(() => titleRef.current?.focus(), 60)
    }
    if (consumeNewTaskRequest()) onNew()
    window.addEventListener(NEW_TASK_EVENT, onNew)
    return () => window.removeEventListener(NEW_TASK_EVENT, onNew)
  }, [])

  // Notification deep link: open the referenced task's drawer. Also
  // listen for the wake-up event, for clicks made while already here.
  const [focusTick, setFocusTick] = useState(0)
  useEffect(() => {
    const onFocus = () => setFocusTick(x => x + 1)
    window.addEventListener(FOCUS_EVENT, onFocus)
    return () => window.removeEventListener(FOCUS_EVENT, onFocus)
  }, [])
  useEffect(() => {
    if (!tasks.length) return
    try {
      const focus = JSON.parse(sessionStorage.getItem('nexus-focus') || 'null')
      if (focus?.view === 'tasks' && focus.task_id) {
        const task = tasks.find(x => x.id === focus.task_id)
        if (task) { setDetail(task); sessionStorage.removeItem('nexus-focus') }
      }
    } catch { /* ignore */ }
  }, [tasks, focusTick])

  const getStatusBadge = (status: string) => {
    const statusMap: Record<string, { text: string; class: string }> = {
      queued: { text: t("في الانتظار"), class: 'status-queued' },
      running: { text: t("جاري التنفيذ"), class: 'status-running' },
      completed: { text: t("مكتمل"), class: 'status-completed' },
      failed: { text: t("فشل"), class: 'status-failed' },
      waiting_for_approval: { text: t("ينتظر الموافقة"), class: 'status-waiting' },
      waiting_for_input: { text: t("ينتظر إدخالًا"), class: 'status-waiting' },
      blocked: { text: t("متوقف"), class: 'status-failed' },
      cancelled: { text: t("ملغي"), class: 'status-unknown' },
      draft: { text: t("مسودة"), class: 'status-unknown' },
    }
    return statusMap[status] || { text: status, class: 'status-unknown' }
  }

  if (loading && tasks.length === 0) {
    return <SkeletonCards />
  }

  return (
    <section className="section">
      <div className="section-header">
        <h2>{t("المهام")}</h2>
        <button type="button" ref={createToggleRef} aria-expanded={showCreateForm} className="btn btn-secondary" onClick={() => setShowCreateForm(!showCreateForm)}>
          {showCreateForm ? t("إلغاء") : t("إنشاء مهمة جديدة")}
        </button>
      </div>

      {error && <ErrorState message={error} onRetry={loadTasks} />}

      {showCreateForm && (
        <div className="card create-task-form"
          onKeyDown={(e) => { if (e.key === 'Escape' && !preview) closeCreateForm() }}>
          <h3>{t("إنشاء مهمة جديدة")}</h3>
          <div className="form-group">
            <label htmlFor="task-title">{t("عنوان المهمة")}</label>
            <input id="task-title" required aria-required="true" ref={titleRef} autoFocus
              type="text"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder={t("مثال: كتابة سرد قصصي")}
            />
          </div>
          <div className="form-group">
            <label htmlFor="task-prompt">{t("الموجه (البريد)")}</label>
            <textarea id="task-prompt" required aria-required="true"
              value={newPrompt}
              onChange={(e) => setNewPrompt(e.target.value)}
              placeholder={t("أدخل الموجه هنا...")}
              rows={4}
            />
          </div>
          <div className="form-group">
            <label htmlFor="task-employee">{t("اختيار الموظف")}</label>
            <select id="task-employee" required aria-required="true"
              value={selectedEmployeeId}
              onChange={(e) => setSelectedEmployeeId(e.target.value)}
            >
              <option value="">{t("اختر موظفاً")}</option>
              {employees.map(e => (
                <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
              ))}
            </select>
          </div>
<label className="create-task-check"><input type="checkbox" checked={requiresApproval} onChange={e=>setRequiresApproval(e.target.checked)} />{t("تتطلب موافقتي قبل التنفيذ")}</label>
          <div className="form-group advanced-only">
            <label>{t("رموز الإخراج المتوقعة لكل خطوة")}</label>
            <input type="number" min={0} max={200000} step={100} value={expectedTokens}
              onChange={e => setExpectedTokens(e.target.value)} />
          </div>
          {draftMeta.restored && (
            <p className="ux-draft-note" role="status">
              {t("استُعيدت مسودة محفوظة تلقائيًا على هذا الجهاز.")}
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => { draftMeta.discard(); setPreview(null) }}>
                {t("تجاهل المسودة")}
              </button>
            </p>
          )}
{formError && <p className="form-error" role="alert">{formError}</p>}
          <div className="ux-actions">
            <button type="button" className="btn btn-secondary" onClick={handlePreviewPlan} disabled={previewBusy}>
              {previewBusy ? t("جاري التحميل...") : t("معاينة الخطة")}
            </button>
            <button className="btn btn-primary" onClick={handleCreateTask} disabled={submitting}>
              {t("إنشاء المهمة")}
            </button>
          </div>
          {preview && <PlanPreviewView preview={preview} />}
        </div>
      )}

      {loading && tasks.length > 0 && <div className="section-loading" role="status">{t("جاري التحميل...")}</div>}

      {hasLoaded && !loading && !error && tasks.length === 0 && (
<EmptyState title={t("لا توجد مهام. أنشئ مهمة جديدة أولاً.")} actionLabel={t("إنشاء مهمة جديدة")} onAction={() => setShowCreateForm(true)} />
      )}

      {tasks.length > 0 && (
        <>
        <div className="summary-strip" role="status">
          <span className="summary-chip">{t("المهام")}: {tasks.length}</span>
          <span className="summary-chip">{t("مهام جارية")}: {tasks.filter(x => ['running', 'queued'].includes(x.status)).length}</span>
          <span className="summary-chip">{t("مهام مكتملة")}: {tasks.filter(x => x.status === 'completed').length}</span>
          <input type="search" value={query} onChange={e => setQuery(e.target.value)}
            placeholder={t("ابحث في المهام...")} aria-label={t("بحث")}
            style={{ flex: '1 1 220px', padding: '8px 14px', borderRadius: 999, border: '1px solid var(--color-border)', font: 'inherit' }} />
          <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)} aria-label={t("الحالة")}
            style={{ flex: '0 1 190px', padding: '8px 14px', borderRadius: 999, border: '1px solid var(--color-border)', font: 'inherit', background: 'var(--color-bg-primary)' }}>
            <option value="all">{t("الكل")}</option>
            {[...new Set(tasks.map(x => x.status))].map(s => (
              <option key={s} value={s}>{getStatusBadge(s).text}</option>
            ))}
          </select>
        </div>
        <div className="tasks-list">
          {tasks
            .filter(task => statusFilter === 'all' || task.status === statusFilter)
            .filter(task => !query.trim() || task.title.toLowerCase().includes(query.trim().toLowerCase()) || task.prompt.toLowerCase().includes(query.trim().toLowerCase()))
            .length === 0 && (
            <p className="empty-state" role="status">{t("لا نتائج")}</p>
          )}
          {tasks
            .filter(task => statusFilter === 'all' || task.status === statusFilter)
            .filter(task => !query.trim() || task.title.toLowerCase().includes(query.trim().toLowerCase()) || task.prompt.toLowerCase().includes(query.trim().toLowerCase()))
            .map((task) => {
            const statusInfo = getStatusBadge(task.status)
            return (
              <div key={task.id} className="task-card clickable" role="button" tabIndex={0} onClick={() => setDetail(task)} onKeyDown={e => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); setDetail(task) } }}>
                <div className="task-info">
                  <h3>{task.title}</h3>
                  <span className={`status-badge ${statusInfo.class}`}>{statusInfo.text}</span>
                  <p className="task-prompt">{task.prompt.substring(0, 100)}...</p>
                  <p className="task-assignee">{t("المسؤول")}: {employees.find(e => e.id === task.employee_id)?.name || t("الموظف")}</p>
                  <p className="task-timestamp"><strong>{t("أُنشئت في")}:</strong> <span dir="auto">{formatDateTime(task.created_at)}</span></p>
                  {task.started_at && (
                    <p className="task-timestamp"><strong>{t("بدأ في:")}</strong> <span dir="auto">{formatDateTime(task.started_at)}</span></p>
                  )}
                </div>

                {task.status === 'completed' && task.result_text && (
                  <div className="task-result">
                    <strong>{t("النتيجة:")}</strong>
                    <pre>{task.result_text.substring(0, 200)}...</pre>
                  </div>
                )}

                {task.status === 'failed' && task.error && (
                  <div className="task-error">
                    <strong>{t("خطأ:")}</strong> {task.error}
                  </div>
                )}

                <div className="task-actions">
                  {task.status === 'queued' && (
                    <button
                      className="btn btn-success"
                      onClick={e => { e.stopPropagation(); handleRunTask(task.id) }}
                    >
                      {t("تنفيذ")}
                    </button>
                  )}
                  {task.status === 'running' && (
                    <span className="status-badge status-running">{t("جاري التنفيذ...")}</span>
                  )}
                </div>
              </div>
            )
          })}
        </div>
        </>
      )}
      {detail && <TaskDrawer task={detail} onClose={() => setDetail(null)}
        employeeName={employees.find(e => e.id === detail.employee_id)?.name}
        onRun={async (id: string) => { setDetail(null); await handleRunTask(id) }} />}
      {runPreview && (
        <div className="modal-overlay" onClick={() => setRunPreview(null)} role="dialog" aria-modal="true" aria-label={t("معاينة الخطة")}>
          <div className="modal ux-modal" onClick={e => e.stopPropagation()}>
            <div className="ux-modal-head">
              <h3>{t("معاينة الخطة")}: {runPreview.task.title}</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setRunPreview(null)} aria-label={t("إغلاق")}>×</button>
            </div>
            <PlanPreviewView preview={runPreview.preview} />
            <div className="ux-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setRunPreview(null)}>{t("إلغاء")}</button>
              <button type="button" className="btn btn-primary"
                disabled={!runPreview.preview.can_run}
                onClick={async () => { const id = runPreview.task.id; setRunPreview(null); await executeRun(id) }}>
                {t("تنفيذ الآن")}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}