import { useState, useEffect } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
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

interface TasksSectionProps {
  companyId: string
}

export function TasksSection({ companyId }: TasksSectionProps) {
  const [tasks, setTasks] = useState<TaskPublic[]>([])
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [newPrompt, setNewPrompt] = useState('')
  const [selectedEmployeeId, setSelectedEmployeeId] = useState<string>('')
  const [detail, setDetail] = useState<TaskPublic | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [submitting, setSubmitting] = useState(false)
  const [requiresApproval, setRequiresApproval] = useState(false)

  useEffect(() => {
    loadTasks()
    loadEmployees()
  }, [companyId])

  const loadTasks = async () => {
    try {
      setLoading(true)
      const data = await listTasks(companyId)
      setTasks(data)
      setError(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل تحميل المهام")))
    } finally {
      setLoading(false)
    }
  }

  const loadEmployees = async () => {
    try {
      const data = await listEmployees(companyId)
      setEmployees(data)
    } catch (err) {
      // Don't show error, employees might not exist yet
    }
  }

  const handleCreateTask = async () => {
    if (submitting) return
    if (!newTitle.trim() || !newPrompt.trim() || !selectedEmployeeId) { setFormError(t("املأ العنوان والتوجيه واختر موظفًا")); return }
    setFormError(null)
    setSubmitting(true)
    try {
      const task = await createTask(companyId, newTitle, newPrompt, selectedEmployeeId, requiresApproval)
      notify('success', t("تم إنشاء المهمة"))
      setTasks([...tasks, task])
      setNewTitle('')
      setNewPrompt('')
      setSelectedEmployeeId('')
      setShowCreateForm(false)
    } catch (err) {
      setError(friendlyError(err, t("فشل إنشاء المهمة")))
    } finally { setSubmitting(false) }
  }

  const handleRunTask = async (taskId: string) => {
    try {
      const updatedTask = await runTask(companyId, taskId)
      notify('info', t("بدأ تنفيذ المهمة"))
      setTasks(tasks.map(t => t.id === taskId ? updatedTask : t))
    } catch (err) {
      setError(friendlyError(err, t("فشل تنفيذ المهمة")))
    }
  }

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
        <button className="btn btn-secondary" onClick={() => setShowCreateForm(!showCreateForm)}>
          {showCreateForm ? t("إلغاء") : t("إنشاء مهمة جديدة")}
        </button>
      </div>

      {error && <ErrorState message={error} onRetry={loadTasks} />}

      {showCreateForm && (
        <div className="card">
          <h3>{t("إنشاء مهمة جديدة")}</h3>
          <div className="form-group">
            <label>{t("عنوان المهمة")}</label>
            <input required aria-required="true"
              type="text"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder={t("مثال: كتابة سرد قصصي")}
            />
          </div>
          <div className="form-group">
            <label>{t("الموجه (البريد)")}</label>
            <textarea required aria-required="true"
              value={newPrompt}
              onChange={(e) => setNewPrompt(e.target.value)}
              placeholder={t("أدخل الموجه هنا...")}
              rows={4}
            />
          </div>
          <div className="form-group">
            <label>{t("اختيار الموظف")}</label>
            <select required aria-required="true"
              value={selectedEmployeeId}
              onChange={(e) => setSelectedEmployeeId(e.target.value)}
            >
              <option value="">{t("اختر موظفاً")}</option>
              {employees.map(e => (
                <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
              ))}
            </select>
          </div>
<label style={{display:'flex',gap:8,alignItems:'center'}}><input type="checkbox" checked={requiresApproval} onChange={e=>setRequiresApproval(e.target.checked)} />{t("تتطلب موافقتي قبل التنفيذ")}</label>
{formError && <p className="form-error" role="alert">{formError}</p>}
          <button className="btn btn-primary" onClick={handleCreateTask} disabled={submitting}>
            {t("إنشاء المهمة")}
          </button>
        </div>
      )}

      {loading && <div className="section-loading">{t("جاري التحميل...")}</div>}

      {!loading && tasks.length === 0 && (
<EmptyState title={t("لا توجد مهام. أنشئ مهمة جديدة أولاً.")} actionLabel={t("إنشاء مهمة جديدة")} onAction={() => setShowCreateForm(true)} />
      )}

      {!loading && tasks.length > 0 && (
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
            .filter(task => !query.trim() || task.title.includes(query.trim()) || task.prompt.includes(query.trim()))
            .map((task) => {
            const statusInfo = getStatusBadge(task.status)
            return (
              <div key={task.id} className="task-card clickable" role="button" tabIndex={0} onClick={() => setDetail(task)} onKeyDown={e => { if (e.key === 'Enter') setDetail(task) }}>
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
        onRun={async (id: string) => { await handleRunTask(id); setDetail(null) }} />}
    </section>
  )
}