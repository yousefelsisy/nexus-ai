import { useState, useEffect } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  listEmployees,
  createEmployee,
  updateEmployee,
  deleteEmployee,
  listDepartments,
  EmployeePublic,
  EmployeeCreate,
  EMPLOYEE_RANKS,
  TASK_SCOPES,
  MEMORY_SCOPES,
  ACTION_PERMISSIONS,
  DepartmentPublic,
} from '../api/employees'
import { listProviders, ProviderPublic } from '../api/providers'
import { listTasks } from '../api/tasks'
import { listCompanies, CompanyPublic } from '../api/companies'
import { t, formatDate } from '../i18n'
import { SkeletonCards, EmptyState } from './uiStates'
import { EmployeeDrawer, ErrorState } from './Round4'

interface EmployeeFormProps {
  employee?: EmployeePublic
  onClose: () => void
  onSaved: () => void
  providers: ProviderPublic[]
  departments: DepartmentPublic[]
  allEmployees: EmployeePublic[]
}

function EmployeeForm({ employee, onClose, onSaved, providers, departments, allEmployees }: EmployeeFormProps) {
  const [name, setName] = useState(employee?.name || '')
  const [role, setRole] = useState(employee?.role || '')
  const [systemPrompt, setSystemPrompt] = useState(employee?.system_prompt || '')
  const [providerId, setProviderId] = useState(employee?.provider_connection_id || '')
  const [modelIdInput, setModelIdInput] = useState(employee?.provider_model_id || '')
  const [departmentId, setDepartmentId] = useState(employee?.department_id || '')
  const [rank, setRank] = useState(employee?.rank || 'member')
  const [managerId, setManagerId] = useState(employee?.manager_id || '')
  const [assignerId, setAssignerId] = useState(employee?.assigner_id || '')
  const [memoryScopes, setMemoryScopes] = useState<string[]>(employee?.memory_scopes || ['company', 'employee', 'task'])
  const [taskScope, setTaskScope] = useState(employee?.task_scope || 'own')
  const [actionPermissions, setActionPermissions] = useState({
    can_edit_office: employee?.can_edit_office || false,
    can_hire: employee?.can_hire || false,
    can_create_department: employee?.can_create_department || false,
    can_fire: employee?.can_fire || false,
    can_manage_tasks: employee?.can_manage_tasks || false,
    can_manage_memory: employee?.can_manage_memory || false,
  })
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const selectedProvider = providers.find(p => p.id === providerId)
  const selectedDepartment = departments.find(d => d.id === departmentId)
  const selectedManager = allEmployees.find(e => e.id === managerId)
  const selectedAssigner = allEmployees.find(e => e.id === assignerId)

  const handleMemoryScopeChange = (scope: string) => {
    setMemoryScopes(prev => prev.includes(scope)
      ? prev.filter(s => s !== scope)
      : [...prev, scope]
    )
  }

  const handleActionPermissionChange = (key: keyof typeof actionPermissions) => {
    setActionPermissions(prev => ({
      ...prev,
      [key]: !prev[key],
    }))
  }

  const handleSubmit = async () => {
    if (!name.trim() || !role.trim()) {
      setError(t("الاسم والدور مطلوبان"))
      return
    }
    if (providerId && !modelIdInput.trim()) { setError(t("أدخل معرف النموذج")); return }
    if (loading) return

    setLoading(true)
    setError(null)

    try {
      const data: EmployeeCreate = {
        name: name.trim(),
        role: role.trim(),
        system_prompt: systemPrompt.trim() || null,
        provider_connection_id: providerId || null,
        provider_model_id: modelIdInput.trim() || null,
        department_id: departmentId || null,
        rank,
        manager_id: managerId || null,
        memory_scopes: memoryScopes,
        task_scope: taskScope,
        assigner_id: assignerId || null,
        ...actionPermissions,
      }

      if (employee?.id) {
        await updateEmployee(employee.company_id, employee.id, data)
      } else {
        await createEmployee(employee?.company_id || '', data)
      }
      onSaved()
      onClose()
    } catch (err) {
      setError(friendlyError(err, employee ? t("فشل تعديل الموظف") : t("فشل إنشاء الموظف")))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-card card" onClick={e => e.stopPropagation()}>
        <h3>{employee?.id ? t("تعديل الموظف") : t("إنشاء موظف")}</h3>

        {error && <div className="error-message" role="alert">{error}</div>}

        <div className="form">
          <div className="form-group">
            <label>{t("الاسم")}</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t("اسم الموظف")}
            />
          </div>

          <div className="form-group">
            <label>{t("الدور")}</label>
            <input
              type="text"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              placeholder={t("مثال: كاتب محتوى")}
            />
          </div>

          <div className="form-group">
            <label>{t("تعليمات الموظف")}</label>
            <textarea
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              placeholder={t("الدليل للمُمثل النظامي...")}
              rows={3}
            />
          </div>

          <div className="form-group">
            <label>{t("القسم")}</label>
            <select
              value={departmentId}
              onChange={(e) => setDepartmentId(e.target.value)}
            >
              <option value="">{t("بدون قسم")}</option>
              {departments.map(d => (
                <option key={d.id} value={d.id}>{d.name}</option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label>{t("الرتبة")}</label>
            <select
              value={rank}
              onChange={(e) => setRank(e.target.value)}
            >
              {EMPLOYEE_RANKS.map(r => (
                <option key={r.value} value={r.value}>{t(r.label)}</option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label>{t("المدير")}</label>
            <select
              value={managerId}
              onChange={(e) => setManagerId(e.target.value)}
            >
              <option value="">{t("بدون مدير")}</option>
              {allEmployees
                .filter(e => e.id !== employee?.id)
                .map(e => (
                  <option key={e.id} value={e.id}>{e.name} ({e.rank})</option>
                ))}
            </select>
          </div>

          <div className="form-group">
            <label>{t("المُسند (من يعين المهام)")}</label>
            <select
              value={assignerId}
              onChange={(e) => setAssignerId(e.target.value)}
            >
              <option value="">{t("أي مدير/مالك")}</option>
              {allEmployees.map(e => (
                <option key={e.id} value={e.id}>{e.name} ({e.rank})</option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label>{t("المزود")}</label>
            <select
              value={providerId}
              onChange={(e) => setProviderId(e.target.value)}
            >
              <option value="">{t("اختر مزوداً")}</option>
              {providers.map(p => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </div>

          {selectedProvider && (
            <div className="form-group">
              <label>{t("معرف النموذج")}</label>
              <input
                type="text"
                value={modelIdInput}
                onChange={(e) => setModelIdInput(e.target.value)}
                placeholder={t("مثال: gpt-4, llama-3")}
              />
            </div>
          )}

          <div className="form-group">
            <label>{t("نطاق المهمة")}</label>
            <select
              value={taskScope}
              onChange={(e) => setTaskScope(e.target.value)}
            >
              {TASK_SCOPES.map(s => (
                <option key={s.value} value={s.value}>{t(s.label)}</option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label>{t("نطاقات الذاكرة")}</label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
              {MEMORY_SCOPES.map(scope => (
                <label key={scope.value} style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={memoryScopes.includes(scope.value)}
                    onChange={() => handleMemoryScopeChange(scope.value)}
                  />
                  <span>{t(scope.label)}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="form-group">
            <label>{t("صلاحيات الإجراءات")}</label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
              {ACTION_PERMISSIONS.map(perm => (
                <label key={perm.key} style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={actionPermissions[perm.key as keyof typeof actionPermissions]}
                    onChange={() => handleActionPermissionChange(perm.key as keyof typeof actionPermissions)}
                  />
                  <span>{t(perm.label)}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="modal-actions">
            <button className="btn btn-secondary" onClick={onClose} disabled={loading}>
              {t("إلغاء")}
            </button>
            <button className="btn btn-primary" onClick={handleSubmit} disabled={loading}>
              {loading ? t("جاري الحفظ...") : t("حفظ")}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

interface EmployeesSectionProps {
  companyId: string
}

export function EmployeesSection({ companyId }: EmployeesSectionProps) {
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [providers, setProviders] = useState<ProviderPublic[]>([])
  const [departments, setDepartments] = useState<DepartmentPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [editingEmployee, setEditingEmployee] = useState<EmployeePublic | null>(null)
  const [profile, setProfile] = useState<EmployeePublic | null>(null)
  const [workingIds, setWorkingIds] = useState<Set<string>>(new Set())

  useEffect(() => {
    loadEmployees()
    loadProviders()
    loadDepartments()
    // Real presence: employees with a running task right now.
    listTasks(companyId)
      .then(tasks => setWorkingIds(new Set(tasks.filter(x => x.status === 'running').map(x => x.employee_id))))
      .catch(() => setWorkingIds(new Set()))
  }, [companyId])

  const loadEmployees = async () => {
    try {
      setLoading(true)
      const data = await listEmployees(companyId)
      setEmployees(data)
      setError(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل تحميل الموظفين")))
    } finally {
      setLoading(false)
    }
  }

  const loadProviders = async () => {
    try {
      const data = await listProviders()
      setProviders(data)
    } catch (err) {
      // Providers are optional, don't show error
    }
  }

  const loadDepartments = async () => {
    try {
      const data = await listDepartments(companyId)
      setDepartments(data)
    } catch (err) {
      // Departments are optional, don't show error
    }
  }

  const handleSave = async () => {
    // Handled by form's onSaved callback
  }

  const handleDeleteEmployee = async (id: string) => {
    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
    try {
      await deleteEmployee(companyId, id)
      notify('success', t("تم حذف الموظف"))
      setEmployees(employees.filter(e => e.id !== id))
    } catch (err) {
      setError(friendlyError(err, t("فشل حذف الموظف")))
    }
  }

  const openCreateForm = () => {
    setEditingEmployee({
      id: '',
      company_id: companyId,
      name: '',
      role: '',
      system_prompt: null,
      provider_connection_id: null,
      provider_model_id: null,
      status: 'active',
      department_id: null,
      rank: 'member',
      manager_id: null,
      memory_scopes: ['company', 'employee', 'task'],
      task_scope: 'own',
      assigner_id: null,
      can_edit_office: false,
      can_hire: false,
      can_create_department: false,
      can_fire: false,
      can_manage_tasks: false,
      can_manage_memory: false,
      created_at: '',
      updated_at: '',
    })
    setShowCreateForm(true)
  }

  const openEditForm = (employee: EmployeePublic) => {
    setEditingEmployee(employee)
    setShowCreateForm(true)
  }

  if (loading && employees.length === 0) {
    return <SkeletonCards />
  }

  return (
    <section className="section">
      <div className="section-header">
        <h2>{t("الموظفون")}</h2>
        <button className="btn btn-secondary" onClick={openCreateForm}>
          {t("إنشاء موظف")}
        </button>
      </div>

      {error && <ErrorState message={error} onRetry={loadEmployees} />}

      {loading && <div className="section-loading">{t("جاري التحميل...")}</div>}

      {!loading && employees.length === 0 && (
<EmptyState title={t("لا يوجد موظفون. أنشئ موظفاً جديداً أولاً.")} actionLabel={t("إنشاء موظف")} onAction={openCreateForm} />
      )}

      {showCreateForm && editingEmployee && (
        <EmployeeForm
          employee={editingEmployee}
          onClose={() => {
            setShowCreateForm(false)
            setEditingEmployee(null)
          }}
          onSaved={loadEmployees}
          providers={providers}
          departments={departments}
          allEmployees={employees}
        />
      )}

      {!loading && employees.length > 0 && (
        <div className="employees-list">
          {employees.map((employee) => {
            const rankInfo = EMPLOYEE_RANKS.find(r => r.value === employee.rank)
            const department = departments.find(d => d.id === employee.department_id)
            const provider = employee.provider_connection_id ? providers.find(p => p.id === employee.provider_connection_id) : null
            const isWorking = workingIds.has(employee.id)
            const initials = employee.name.split(' ').map(n => n[0]).join('').toUpperCase().slice(0, 2)

            return (
              <div key={employee.id} className="employee-card card clickable" role="button" tabIndex={0} onClick={() => setProfile(employee)} onKeyDown={e => { if (e.key === 'Enter') setProfile(employee) }}>
                <div className="employee-header">
                  <div className="avatar-circle detail-avatar">
                    {initials}
                  </div>
                  {isWorking && <div className="presence-dot" title={t("يعمل")} aria-label={t("يعمل")} />}
                </div>
                <div className="employee-info">
                  <h3><span className="employee-name">{employee.name}</span></h3>
                  <p className="employee-role">{employee.role}</p>
                  <div className="employee-meta">
                    <span className={`status-badge ${employee.status === 'active' ? 'status-completed' : 'status-unknown'}`}>
                      {isWorking ? t("يعمل") : employee.status === 'active' ? t("نشطة") : t("غير نشط")}
                    </span>
                    {department && <span className="employee-department">{department.name}</span>}
                    <span className="rank-badge">
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <circle cx="12" cy="12" r="10" />
                        <path d="M8.5 12l2 2 4-4" />
                      </svg>
                      <span>{rankInfo ? t(rankInfo.label) : employee.rank}</span>
                    </span>
                  </div>
                  {provider && employee.provider_model_id && (
                    <p className="employee-model" title={employee.provider_model_id}>
                      <code style={{ fontFamily: 'ui-monospace, monospace', fontSize: '0.85rem', background: 'var(--color-bg-secondary)', padding: '2px 6px', borderRadius: '4px' }}>
                        {employee.provider_model_id.length > 25 ? employee.provider_model_id.slice(0, 22) + '...' : employee.provider_model_id}
                      </code>
                    </p>
                  )}
                </div>
                <div className="employee-actions">
                  <button
                    className="btn btn-secondary"
                    onClick={e => { e.stopPropagation(); openEditForm(employee) }}
                  >
                    {t("تعديل")}
                  </button>
                  <button
                    className="btn btn-danger"
                    onClick={e => { e.stopPropagation(); handleDeleteEmployee(employee.id) }}
                  >
                    {t("حذف")}
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      )}
      {profile && <EmployeeDrawer employee={profile} onClose={() => setProfile(null)}
        departmentName={departments.find(d => d.id === profile.department_id)?.name}
        managerName={employees.find(e => e.id === profile.manager_id)?.name}
        onEdit={(e: EmployeePublic) => { setProfile(null); openEditForm(e) }} />}
    </section>
  )
}