import { useState, useEffect, useMemo, useRef } from 'react'
import { createPortal } from 'react-dom'
import './officePeople.css'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  listDepartments,
  createDepartment,
  getDepartment,
  updateDepartment,
  deleteDepartment,
  getOrgChart,
  DepartmentPublic,
  DepartmentCreate,
  DepartmentUpdate,
  OrgChartResponse,
  OrgChartNode,
  getRankLabel,
  getRankColor,
} from '../api/org'
import { t } from '../i18n'

interface DepartmentsSectionProps {
  companyId: string
  myRole: string
}

const canManage = (role: string) => role === 'owner' || role === 'admin'

const RANK_ORDER = ['ceo', 'department_head', 'team_lead', 'senior', 'member', 'intern']
const DEPT_COLORS = ['#22d3ee', '#e8930c', '#16a34a', '#2563eb', '#9333ea', '#dc2626', '#db2777', '#64748b']

/** Preset swatches plus a free colour picker, shared by create + edit. */
function DeptColorField({ id, value, onChange }: {
  id: string; value: string; onChange: (color: string) => void
}) {
  return (
    <div className="form-group">
      <label htmlFor={id}>{t("اللون")}</label>
      <div className="nx-color-row">
        {DEPT_COLORS.map(color => (
          <button key={color} type="button" className="nx-swatch" style={{ background: color }}
            aria-label={`${t("اللون")} ${color}`} aria-pressed={value === color}
            onClick={() => onChange(color)} />
        ))}
        <input id={id} className="nx-color-input" type="color" value={value || '#22d3ee'}
          onChange={e => onChange(e.target.value)} />
      </div>
    </div>
  )
}

export function DepartmentsSection({ companyId, myRole }: DepartmentsSectionProps) {
  const [departments, setDepartments] = useState<DepartmentPublic[]>([])
  const [orgChart, setOrgChart] = useState<OrgChartResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Create form state
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createName, setCreateName] = useState('')
  const [createDescription, setCreateDescription] = useState('')
  const [createColor, setCreateColor] = useState('#22d3ee')
  const [createHeadEmployeeId, setCreateHeadEmployeeId] = useState<string | null>(null)
  const [createError, setCreateError] = useState<string | null>(null)

  // Edit form state
  const [editingDept, setEditingDept] = useState<DepartmentPublic | null>(null)
  const [editName, setEditName] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editColor, setEditColor] = useState('')
  const [editHeadEmployeeId, setEditHeadEmployeeId] = useState<string | null>(null)
  const [editError, setEditError] = useState<string | null>(null)

  // Delete confirm
  const [deleteConfirm, setDeleteConfirm] = useState<{ id: string; name: string } | null>(null)

  const seqRef = useRef(0)
  const loadData = async () => {
    const seq = ++seqRef.current
    const forCompany = companyId
    setLoading(true)
    // Settled: org chart failing must not blank the department list
    // (and vice versa); a failed refetch keeps previous data.
    const [depts, chart] = await Promise.allSettled([
      listDepartments(forCompany),
      getOrgChart(forCompany),
    ])
    if (seqRef.current !== seq) return
    if (depts.status === 'fulfilled') setDepartments(depts.value)
    if (chart.status === 'fulfilled') setOrgChart(chart.value)
    setError(depts.status === 'rejected' || chart.status === 'rejected'
      ? t("فشل تحميل البيانات") : null)
    setLoading(false)
  }

  useEffect(() => {
    seqRef.current += 1
    setDepartments([]); setOrgChart(null)
    loadData()
  }, [companyId])

  const anyModalOpen = showCreateForm || !!editingDept || !!deleteConfirm
  useEffect(() => {
    if (!anyModalOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setShowCreateForm(false); setEditingDept(null); setDeleteConfirm(null)
    }
    window.addEventListener('keydown', onKey)
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = prevOverflow
    }
  }, [anyModalOpen])

  const handleCreateDepartment = async () => {
    if (creating) return
    if (!createName.trim()) { setCreateError(t("املأ جميع الحقول المطلوبة")); document.getElementById('dept-name')?.focus(); return }
    if (departments.some(d => d.name.trim().toLowerCase() === createName.trim().toLowerCase())) {
      setCreateError(t("يوجد قسم بنفس الاسم بالفعل في هذه الشركة. اختر اسمًا مختلفًا."))
      document.getElementById('dept-name')?.focus()
      return
    }
    setCreating(true)
    try {
      setCreateError(null)
      const data: DepartmentCreate = {
        name: createName.trim(),
        description: createDescription.trim() || undefined,
        color: createColor || undefined,
        head_employee_id: createHeadEmployeeId || undefined,
      }
      const dept = await createDepartment(companyId, data)
      notify('success', t("تم إنشاء القسم"))
      setDepartments([dept, ...departments])
      if (orgChart) {
        setOrgChart({ ...orgChart, departments: [dept, ...orgChart.departments] })
      }
      setShowCreateForm(false)
      requestAnimationFrame(() => document.querySelector<HTMLElement>('[data-dept-create]')?.focus())
      setCreateName('')
      setCreateDescription('')
      setCreateColor('#22d3ee')
      setCreateHeadEmployeeId(null)
    } catch (err) {
      setCreateError(friendlyError(err, t("فشل إنشاء القسم")))
    } finally { setCreating(false) }
  }

  const handleEditDepartment = async () => {
    if (!editingDept) return
    if (editName.trim() && departments.some(d => d.id !== editingDept.id
      && d.name.trim().toLowerCase() === editName.trim().toLowerCase())) {
      setEditError(t("يوجد قسم بنفس الاسم بالفعل في هذه الشركة. اختر اسمًا مختلفًا."))
      return
    }
    try {
      setEditError(null)
      const data: DepartmentUpdate = {
        name: editName.trim() || undefined,
        description: editDescription.trim() || undefined,
        color: editColor || undefined,
        head_employee_id: editHeadEmployeeId || undefined,
      }
      const dept = await updateDepartment(companyId, editingDept.id, data)
      setDepartments(departments.map(d => d.id === editingDept.id ? dept : d))
      if (orgChart) {
        setOrgChart({
          ...orgChart,
          departments: orgChart.departments.map(d => d.id === editingDept.id ? dept : d)
        })
      }
      setEditingDept(null)
      requestAnimationFrame(() => document.querySelector<HTMLElement>('[data-dept-create]')?.focus())
    } catch (err) {
      setEditError(friendlyError(err, t("فشل تحديث القسم")))
    }
  }

  const handleDeleteDepartment = async () => {
    if (!deleteConfirm) return
    try {
      await deleteDepartment(companyId, deleteConfirm.id)
      notify('success', t("تم حذف القسم"))
      setDepartments(departments.filter(d => d.id !== deleteConfirm.id))
      if (orgChart) {
        setOrgChart({
          ...orgChart,
          departments: orgChart.departments.filter(d => d.id !== deleteConfirm.id)
        })
      }
      setDeleteConfirm(null)
      requestAnimationFrame(() => {
        const next = document.querySelector<HTMLElement>('[data-dept-delete]')
          || document.querySelector<HTMLElement>('[data-dept-create]')
        next?.focus()
      })
    } catch (err) {
      setError(friendlyError(err, t("فشل حذف القسم")))
    }
  }

  const startEdit = (dept: DepartmentPublic) => {
    setEditingDept(dept)
    setEditName(dept.name)
    setEditDescription(dept.description || '')
    setEditColor(dept.color || '#22d3ee')
    setEditHeadEmployeeId(dept.head_employee_id || null)
  }

  // Flatten org chart for employee select options
  const employeeOptions = useMemo(() => {
    if (!orgChart) return []
    const options: { id: string; label: string }[] = []
    const traverse = (nodes: OrgChartNode[], depth = 0) => {
      nodes.forEach(node => {
        const prefix = '  '.repeat(depth)
        const rankLabel = getRankLabel(node.rank)
        options.push({
          id: node.id,
          label: `${prefix}${node.name} (${rankLabel})${node.is_department_head ? ' 👑' : ''}`,
        })
        if (node.children.length) {
          traverse(node.children, depth + 1)
        }
      })
    }
    traverse(orgChart.tree)
    return options
  }, [orgChart])

  const renderOrgTree = (nodes: OrgChartNode[], depth = 0) => {
    return (
      <ul key={`org-${depth}`} style={{
        paddingInlineStart: depth > 0 ? 'var(--spacing-xl)' : 0,
        borderInlineStart: depth > 0 ? '2px solid var(--color-border)' : 'none',
        marginInlineStart: depth > 0 ? 'var(--spacing-md)' : 0,
        listStyle: 'none',
      }}>
        {nodes.map(node => {
          const dept = orgChart?.departments.find(d => d.id === node.department_id)
          return (
            <li key={node.id} style={{ marginBottom: 'var(--spacing-md)', animation: 'fadeSlideIn 0.3s ease-out' }}>
              <div className="nx-org-row" style={{
                display: 'flex',
                alignItems: 'center',
                gap: 'var(--spacing-sm)',
                padding: 'var(--spacing-sm) var(--spacing-md)',
                backgroundColor: 'var(--color-bg-primary)',
                borderRadius: 'var(--border-radius)',
                border: '1px solid var(--color-border)',
                boxShadow: 'var(--shadow-sm)',
              }}>
                {/* Rank badge */}
                <span className="status-badge" style={{
                  backgroundColor: getRankColor(node.rank), color: '#fff',
                  fontSize: '0.82rem',
                  padding: '2px 8px',
                  minWidth: '80px',
                  textAlign: 'center',
                }}>
                  {getRankLabel(node.rank)}
                </span>
                {/* Department head indicator */}
                {node.is_department_head && (
                  <span style={{
                    color: 'var(--color-warning)',
                    fontSize: '0.875rem',
                    marginInlineStart: 'var(--spacing-xs)',
                  }}>👑</span>
                )}
                {/* Name */}
                <strong style={{ flex: 1, textAlign: 'start' }}>{node.name}</strong>
                {/* Role */}
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '0.82rem' }}>
                  {node.role}
                </span>
                {/* Department color dot */}
                {dept?.color && (
                  <span style={{
                    width: '12px',
                    height: '12px',
                    borderRadius: '50%',
                    backgroundColor: dept.color,
                    border: '2px solid var(--color-bg-primary)',
                    marginInlineEnd: 'var(--spacing-xs)',
                  }}></span>
                )}
              </div>
              {node.children.length > 0 && (
                <div style={{ marginTop: 'var(--spacing-sm)' }}>
                  {renderOrgTree(node.children, depth + 1)}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    )
  }

  if (loading && departments.length === 0) {
    return <div className="section-loading">{t("جاري التحميل...")}</div>
  }

  return (
    <section className="section departments-section nx-people-section">
      <div className="section-header">
        <h2>{t("الأقسام")}</h2>
        {canManage(myRole) && (
          <button className="btn btn-primary" data-dept-create onClick={() => setShowCreateForm(true)}>
            {t("إضافة قسم")}
          </button>
        )}
      </div>

      {error && <div className="error-message">{error}</div>}

      {/* Create / edit / delete: large centered modals portalled to
          <body>, so no ancestor can shrink them to the top of the page. */}
      {showCreateForm && createPortal(
        <div className="nx-modal-overlay" onClick={() => setShowCreateForm(false)}>
          <div className="nx-modal-card nx-modal-card--medium" role="dialog" aria-modal="true"
            aria-labelledby="create-dept-title" onClick={e => e.stopPropagation()}>
            <div className="nx-modal-head">
              <h3 id="create-dept-title">{t("إنشاء قسم جديد")}</h3>
              <button type="button" className="nx-modal-close" onClick={() => setShowCreateForm(false)}
                aria-label={t("إغلاق")} title={t("إغلاق")}>×</button>
            </div>
            <div className="nx-modal-body">
              {createError && <div className="error-message" role="alert">{createError}</div>}
              <div className="form-group">
                <label htmlFor="dept-name">{t("اسم القسم *")}</label>
                <input id="dept-name" type="text" value={createName} autoFocus
                  onChange={e => setCreateName(e.target.value)}
                  placeholder={t("مثال: الهندسة، المبيعات، الموارد البشرية")} />
              </div>
              <div className="form-group">
                <label htmlFor="dept-description">{t("الوصف")}</label>
                <textarea id="dept-description" value={createDescription} rows={4}
                  onChange={e => setCreateDescription(e.target.value)}
                  placeholder={t("وصف مختصر للقسم")} />
              </div>
              <DeptColorField id="dept-color" value={createColor} onChange={setCreateColor} />
              <div className="form-group">
                <label htmlFor="dept-head">{t("رئيس القسم")}</label>
                <select id="dept-head" value={createHeadEmployeeId || ''}
                  onChange={e => setCreateHeadEmployeeId(e.target.value || null)}>
                  <option value="">{t("— لا يوجد —")}</option>
                  {employeeOptions.map(opt => <option key={opt.id} value={opt.id}>{opt.label}</option>)}
                </select>
              </div>
            </div>
            <div className="nx-modal-foot">
              <button type="button" className="btn btn-secondary" onClick={() => setShowCreateForm(false)}>{t("إلغاء")}</button>
              <button type="button" className="btn btn-primary" onClick={handleCreateDepartment} disabled={creating}>{t("إنشاء")}</button>
            </div>
          </div>
        </div>, document.body)}

      {editingDept && createPortal(
        <div className="nx-modal-overlay" onClick={() => setEditingDept(null)}>
          <div className="nx-modal-card nx-modal-card--medium" role="dialog" aria-modal="true"
            aria-labelledby="edit-dept-title" onClick={e => e.stopPropagation()}>
            <div className="nx-modal-head">
              <h3 id="edit-dept-title">{t("تعديل القسم:")} {editingDept.name}</h3>
              <button type="button" className="nx-modal-close" onClick={() => setEditingDept(null)}
                aria-label={t("إغلاق")} title={t("إغلاق")}>×</button>
            </div>
            <div className="nx-modal-body">
              {editError && <div className="error-message" role="alert">{editError}</div>}
              <div className="form-group">
                <label htmlFor="edit-dept-name">{t("اسم القسم *")}</label>
                <input id="edit-dept-name" type="text" value={editName} autoFocus
                  onChange={e => setEditName(e.target.value)} />
              </div>
              <div className="form-group">
                <label htmlFor="edit-dept-description">{t("الوصف")}</label>
                <textarea id="edit-dept-description" value={editDescription} rows={4}
                  onChange={e => setEditDescription(e.target.value)} />
              </div>
              <DeptColorField id="edit-dept-color" value={editColor} onChange={setEditColor} />
              <div className="form-group">
                <label htmlFor="edit-dept-head">{t("رئيس القسم")}</label>
                <select id="edit-dept-head" value={editHeadEmployeeId || ''}
                  onChange={e => setEditHeadEmployeeId(e.target.value || null)}>
                  <option value="">{t("— لا يوجد —")}</option>
                  {employeeOptions.map(opt => <option key={opt.id} value={opt.id}>{opt.label}</option>)}
                </select>
              </div>
            </div>
            <div className="nx-modal-foot">
              <button type="button" className="btn btn-secondary" onClick={() => setEditingDept(null)}>{t("إلغاء")}</button>
              <button type="button" className="btn btn-primary" onClick={handleEditDepartment}>{t("حفظ")}</button>
            </div>
          </div>
        </div>, document.body)}

      {deleteConfirm && createPortal(
        <div className="nx-modal-overlay" onClick={() => setDeleteConfirm(null)}>
          <div className="nx-modal-card nx-modal-card--small" role="dialog" aria-modal="true"
            aria-labelledby="delete-dept-title" onClick={e => e.stopPropagation()}>
            <div className="nx-modal-head">
              <h3 id="delete-dept-title">{t("حذف القسم")}</h3>
              <button type="button" className="nx-modal-close" onClick={() => setDeleteConfirm(null)}
                aria-label={t("إغلاق")} title={t("إغلاق")}>×</button>
            </div>
            <div className="nx-modal-body">
              <p>{t("هل أنت متأكد من حذف قسم")} <strong>{deleteConfirm.name}</strong>{t("؟ لا يمكن التراجع عن هذا الإجراء.")}</p>
            </div>
            <div className="nx-modal-foot">
              <button type="button" className="btn btn-secondary" onClick={() => setDeleteConfirm(null)}>{t("إلغاء")}</button>
              <button type="button" className="btn btn-danger" onClick={handleDeleteDepartment}>{t("حذف")}</button>
            </div>
          </div>
        </div>, document.body)}

      {/* Departments List */}
      <div className="card" style={{ marginBottom: 'var(--spacing-xl)' }}>
        <h3>{t("قائمة الأقسام")}</h3>
        {departments.length === 0 ? (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-xl)' }}>
            {t("لا توجد أقسام.")} {canManage(myRole) ? t("أنشئ أول قسم لبدء تنظيم شركتك.") : ''}
          </p>
        ) : (
          <div className="nx-dept-grid">
            {departments.map((dept, index) => (
              <div key={dept.id} className="card nx-dept-card" style={{
                borderInlineStart: dept.color ? `4px solid ${dept.color}` : 'none',
                animation: `fadeSlideIn 0.3s ease-out ${index * 0.05}s both`,
                position: 'relative',
              }}>
                <div className="nx-dept-card-head" style={{ marginBottom: 'var(--spacing-sm)' }}>
                  <h4 style={{ margin: 0 }}>{dept.name}</h4>
                  {canManage(myRole) && (
                    <div className="nx-dept-card-actions">
                      <button
                        className="btn btn-secondary"
                        onClick={() => startEdit(dept)}
                        style={{ padding: 'var(--spacing-xs) var(--spacing-sm)', fontSize: '0.82rem' }}
                      >
                        {t("تعديل")}
                      </button>
                      <button
                        className="btn btn-danger"
                        data-dept-delete
                        onClick={() => setDeleteConfirm({ id: dept.id, name: dept.name })}
                        style={{ padding: 'var(--spacing-xs) var(--spacing-sm)', fontSize: '0.82rem' }}
                      >
                        {t("حذف")}
                      </button>
                    </div>
                  )}
                </div>
                {dept.description && (
                  <p style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem', marginBottom: 'var(--spacing-sm)' }}>
                    {dept.description}
                  </p>
                )}
                {dept.head_employee_id && (
                  <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 'var(--spacing-sm)',
                    padding: 'var(--spacing-sm)',
                    backgroundColor: 'var(--color-bg-secondary)',
                    borderRadius: 'var(--border-radius)',
                    fontSize: '0.875rem',
                  }}>
                    <span style={{ color: 'var(--color-warning)' }}>👑</span>
                    <span>{t("رئيس القسم:")} </span>
                    <strong>{orgChart?.tree.flatMap(n => {
                      const found: OrgChartNode[] = []
                      const search = (nodes: OrgChartNode[]) => {
                        nodes.forEach(node => {
                          if (node.id === dept.head_employee_id) found.push(node)
                          if (node.children.length) search(node.children)
                        })
                      }
                      search(orgChart?.tree || [])
                      return found
                    })[0]?.name || dept.head_employee_id.slice(0, 8) + '...'}</strong>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Org Chart */}
      <div className="card">
        <h3>{t("المخطط التنظيمي")}</h3>
        {orgChart && orgChart.tree.length === 0 ? (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-xl)' }}>
            {t("لا يوجد موظفون في المخطط التنظيمي. أضف موظفين من تبويب الموظفين.")}
          </p>
        ) : (
          <div className="nx-org-scroll" style={{
            padding: 'var(--spacing-md)',
            minHeight: '300px',
          }}>
            {orgChart && renderOrgTree(orgChart.tree)}
          </div>
        )}
      </div>
    </section>
  )
}