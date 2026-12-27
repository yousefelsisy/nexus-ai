import { useState, useEffect, useRef } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  listCompanies,
  createCompany,
  updateCompany,
  archiveCompany,
  CompanyPublic,
} from '../api/companies'
import { t } from '../i18n'
import { SkeletonCards } from './uiStates'
import { draftKey, useDraftState } from '../shared/drafts'

export function CompaniesSection({ onSelect, userId }: { onSelect?: (id: string | null) => void; userId?: string } = {}) {
  const [companies, setCompanies] = useState<CompanyPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [companyDraft, setCompanyDraft, companyDraftMeta] = useDraftState(
    draftKey('company-create', undefined, userId), { name: '', description: '' },
  )
  const newCompanyName = companyDraft.name
  const newCompanyDesc = companyDraft.description
  const setNewCompanyName = (name: string) => setCompanyDraft(d => ({ ...d, name }))
  const setNewCompanyDesc = (description: string) => setCompanyDraft(d => ({ ...d, description }))
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editName, setEditName] = useState('')
  const [editDesc, setEditDesc] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [hasLoaded, setHasLoaded] = useState(false)
  const seqRef = useRef(0)

  useEffect(() => {
    loadCompanies()
  }, [])

  const loadCompanies = async () => {
    const seq = ++seqRef.current
    try {
      setLoading(true)
      const data = await listCompanies()
      if (seqRef.current !== seq) return
      setCompanies(data)
      setError(null)
      setHasLoaded(true)
    } catch (err) {
      // Keep the previous list on a failed refetch; only the banner
      // changes. Clearing here made companies vanish on any blip.
      if (seqRef.current === seq) {
        setError(friendlyError(err, t("فشل تحميل الشركات")))
        setHasLoaded(true)
      }
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }

  const handleCreateCompany = async () => {
    if (submitting) return
    if (!newCompanyName.trim()) { setError(t("أدخل اسم الشركة")); return }
    setSubmitting(true)

    try {
      const company = await createCompany(newCompanyName, newCompanyDesc)
      notify('success', t("تم إنشاء الشركة"))
      setError(null)
      setCompanies(prev => prev.some(c => c.id === company.id) ? prev : [...prev, company])
      companyDraftMeta.discard()
      setShowCreateForm(false)
      // Open the new company right away: otherwise every company-only nav
      // item stays disabled and the next step is not obvious.
      onSelect?.(company.id)
    } catch (err) {
      setError(friendlyError(err, t("فشل إنشاء الشركة")))
    } finally { setSubmitting(false) }
  }

  const handleUpdateCompany = async (id: string) => {
    if (!editName.trim()) return

    try {
      const company = await updateCompany(id, { name: editName, description: editDesc })
      setCompanies(prev => prev.map(c => c.id === id ? company : c))
      setEditingId(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل تحديث الشركة")))
    }
  }

  const handleArchiveCompany = async (id: string) => {
    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
    try {
      await archiveCompany(id)
      setCompanies(prev => prev.filter(c => c.id !== id))
      // Archiving the selected company must clear the selection, or
      // every company page keeps fetching the archived id.
      try {
        if (JSON.parse(localStorage.getItem('selectedCompany') || 'null') === id) {
          localStorage.removeItem('selectedCompany')
          onSelect?.(null)
        }
      } catch { /* storage unavailable */ }
    } catch (err) {
      setError(friendlyError(err, t("فشل أرشفة الشركة")))
    }
  }

  if (loading && companies.length === 0) {
    return <SkeletonCards />
  }

  return (
    <section className="section">
      <div className="section-header">
        <h2>{t("الشركات")}</h2>
        <button className="btn btn-secondary" onClick={() => setShowCreateForm(!showCreateForm)}>
          {showCreateForm ? t("إلغاء") : t("إنشاء شركة جديدة")}
        </button>
      </div>

      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadCompanies}>{t("إعادة المحاولة")}</button>
        </div>
      )}

      {showCreateForm && (
        <form className="card" onSubmit={(e) => { e.preventDefault(); handleCreateCompany() }}>
          <h3>{t("إنشاء شركة جديدة")}</h3>
          <div className="form-group">
            <label htmlFor="company-name">{t("اسم الشركة")}</label>
            <input
              id="company-name"
              type="text"
              value={newCompanyName}
              onChange={(e) => setNewCompanyName(e.target.value)}
              placeholder={t("اسم الشركة")}
            />
          </div>
          <div className="form-group">
            <label htmlFor="company-desc">{t("وصف الشركة")}</label>
            <textarea
              id="company-desc"
              value={newCompanyDesc}
              onChange={(e) => setNewCompanyDesc(e.target.value)}
              placeholder={t("وصف اختياري")}
              rows={3}
            />
          </div>
          {companyDraftMeta.restored && (
            <p className="ux-draft-note" role="status">
              {t("استُعيدت مسودة محفوظة تلقائيًا على هذا الجهاز.")}
              <button type="button" className="btn btn-secondary btn-sm" onClick={companyDraftMeta.discard}>
                {t("تجاهل المسودة")}
              </button>
            </p>
          )}
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {t("إنشاء")}
          </button>
        </form>
      )}

      {loading && companies.length > 0 && <div className="section-loading" role="status">{t("جاري التحميل...")}</div>}

      {hasLoaded && !loading && !error && companies.length === 0 && (
        <div className="empty-state">
          <p>{t("لا توجد شركات. أنشئ شركة جديدة أولاً.")}</p>
        </div>
      )}

      {companies.length > 0 && (
        <div className="companies-list">
          {companies.map((company) => (
            <div key={company.id} className="company-card">
              {editingId === company.id ? (
                <div className="company-edit-form">
                  <div className="form-group">
                    <input
                      type="text"
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                    />
                  </div>
                  <div className="form-group">
                    <textarea
                      value={editDesc}
                      onChange={(e) => setEditDesc(e.target.value)}
                      rows={2}
                    />
                  </div>
                  <div className="company-actions">
                    <button className="btn btn-success" onClick={() => handleUpdateCompany(company.id)}>
                      {t("حفظ")}
                    </button>
                    <button className="btn btn-secondary" onClick={() => setEditingId(null)}>
                      {t("إلغاء")}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="company-card-content">
                  <div className="company-info">
                    <h3>{company.name}</h3>
                    {company.description && <p className="company-desc">{company.description}</p>}
                    <span className={`status-badge status-${company.status}`}>{company.status === 'active' ? t("نشطة") : company.status}</span>
                  </div>
                  <div className="company-actions">
                    <button className="btn btn-primary" onClick={() => onSelect?.(company.id)}>
                      {t("فتح الشركة")}
                    </button>
                    <button
                      className="btn btn-secondary"
                      onClick={() => {
                        setEditingId(company.id)
                        setEditName(company.name)
                        setEditDesc(company.description || '')
                      }}
                    >
                      {t("تعديل")}
                    </button>
                    <button
                      className="btn btn-danger"
                      onClick={() => handleArchiveCompany(company.id)}
                    >
                      {t("أرشفة")}
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}