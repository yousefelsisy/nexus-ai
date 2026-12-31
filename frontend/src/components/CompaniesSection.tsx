import { useState, useEffect, useRef } from 'react'
import { notify, notifyAction } from './Toasts'
import { friendlyError } from '../shared/errors'
import { requestCountsRefresh } from '../shared/countsRefresh'
import {
  listCompanies,
  createCompany,
  updateCompany,
  archiveCompany,
  deleteCompany,
  restoreCompany,
  CompanyPublic,
} from '../api/companies'
import { leaveCompany } from '../api/collab'
import { SYNC_EVENT } from '../api/ux'
import { t } from '../i18n'
import { SkeletonCards } from './uiStates'
import { draftKey, useDraftState } from '../shared/drafts'
import { pickInitialCompany } from '../shared/selectedCompany'

const ROLE_LABEL: Record<string, string> = {
  owner: "مالك",
  admin: "مشرف",
  member: "عضو",
  viewer: "مشاهد",
}

interface CompaniesSectionProps {
  onSelect?: (id: string | null) => void
  userId?: string
  /** Currently selected company, for the selected badge/state. */
  selectedCompanyId?: string | null
  /**
   * The selected company was deleted/left: App re-points the
   * selection (next active company or null) without navigating away
   * from this page.
   */
  onSelectedRemoved?: (nextId: string | null) => void
  /** A company was renamed: App refreshes the sidebar name at once. */
  onRenamed?: (id: string, name: string) => void
}

export function CompaniesSection({
  onSelect,
  userId,
  selectedCompanyId,
  onSelectedRemoved,
  onRenamed,
}: CompaniesSectionProps = {}) {
  const [companies, setCompanies] = useState<CompanyPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<{ msg: string; retry: boolean } | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const createToggleRef = useRef<HTMLButtonElement>(null)
  const closeCreateForm = () => { setShowCreateForm(false); createToggleRef.current?.focus() }
  const [showArchived, setShowArchived] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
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
    // Two-tab use (sweep 2026-12-29 18:54): a company created in
    // another tab updated the sidebar badge (15s poll) but this list
    // stayed stale until reload. Quietly refetch when the tab regains
    // focus / becomes visible, and on sync events.
    const quiet = () => { void loadCompanies(true) }
    const onVisible = () => { if (document.visibilityState === 'visible') quiet() }
    window.addEventListener('focus', quiet)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener(SYNC_EVENT, quiet)
    // Same 15s cadence as the sidebar badges, so the list cannot lag
    // the badge even when no focus/sync event fires.
    const interval = setInterval(quiet, 15000)
    return () => {
      window.removeEventListener('focus', quiet)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener(SYNC_EVENT, quiet)
      clearInterval(interval)
    }
  }, [])

  const loadCompanies = async (quiet = false) => {
    const seq = ++seqRef.current
    try {
      if (!quiet) setLoading(true)
      const data = await listCompanies()
      if (seqRef.current !== seq) return
      setCompanies(data)
      setError(null)
      setHasLoaded(true)
    } catch (err) {
      // Keep the previous list on a failed refetch; only the banner
      // changes. Clearing here made companies vanish on any blip.
      // A quiet background refetch must not raise a banner either.
      if (seqRef.current === seq && !quiet) {
        setError({ msg: friendlyError(err, t("فشل تحميل الشركات")), retry: true })
        setHasLoaded(true)
      }
    } finally {
      if (seqRef.current === seq && !quiet) setLoading(false)
    }
  }

  const active = companies.filter(c => c.status !== 'archived')
  const archived = companies.filter(c => c.status === 'archived')

  const handleCreateCompany = async () => {
    if (submitting) return
    if (!newCompanyName.trim()) {
      setError({ msg: t("أدخل اسم الشركة"), retry: false })
      // The error banner renders above the form and was off-screen
      // on phones; bring the name field (and banner) into view.
      const input = document.getElementById('company-name')
      input?.scrollIntoView?.({ block: 'center' }); input?.focus()
      return
    }
    // Two companies with the same name are indistinguishable in the
    // sidebar/switcher — block instead of silently creating a twin.
    if (companies.some(c => c.name.trim().toLowerCase() === newCompanyName.trim().toLowerCase())) {
      setError({ msg: t("توجد شركة بنفس الاسم بالفعل. اختر اسمًا مختلفًا."), retry: false })
      return
    }
    setSubmitting(true)
    try {
      const company = await createCompany(newCompanyName, newCompanyDesc)
      requestCountsRefresh()
      notify('success', t("تم إنشاء الشركة"))
      setError(null)
      setCompanies(prev => prev.some(c => c.id === company.id) ? prev : [...prev, company])
      companyDraftMeta.discard()
      setShowCreateForm(false)
      // Open the new company right away: otherwise every company-only nav
      // item stays disabled and the next step is not obvious.
      onSelect?.(company.id)
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل إنشاء الشركة")), retry: true })
    } finally { setSubmitting(false) }
  }

  const handleUpdateCompany = async (id: string) => {
    if (busyId) return
    if (!editName.trim()) {
      setError({ msg: t("أدخل اسم الشركة"), retry: false })
      document.getElementById(`company-edit-name-${id}`)?.focus()
      return
    }
    if (companies.some(c => c.id !== id && c.name.trim().toLowerCase() === editName.trim().toLowerCase())) {
      setError({ msg: t("توجد شركة بنفس الاسم بالفعل. اختر اسمًا مختلفًا."), retry: false })
      document.getElementById(`company-edit-name-${id}`)?.focus()
      return
    }
    setBusyId(id)
    try {
      const company = await updateCompany(id, { name: editName, description: editDesc })
      setCompanies(prev => prev.map(c => c.id === id ? company : c))
      setEditingId(null)
      requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-company-edit="${id}"]`)?.focus())
      onRenamed?.(company.id, company.name)
      notify('success', `${t("شركة")}: ${company.name}`)
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل تحديث الشركة")), retry: true })
    } finally { setBusyId(null) }
  }

  // After the selected company goes away, point the workspace at the
  // next active company (or none) instead of leaving a dead id that
  // locks every company page.
  const afterRemoval = (removedId: string, remaining: CompanyPublic[]) => {
    if (selectedCompanyId === removedId) {
      onSelectedRemoved?.(pickInitialCompany(remaining, null))
    }
  }

  const handleArchiveCompany = async (company: CompanyPublic) => {
    if (busyId) return
    setBusyId(company.id)
    try {
      const archivedCompany = await archiveCompany(company.id)
      const wasSelected = selectedCompanyId === company.id
      // Archiving is one click with no confirm; give it the same Undo
      // every other reversible action gets (sweep 2026-12-31 06:54).
      notifyAction(t("تمت أرشفة الشركة"), t("تراجع"), () => {
        restoreCompany(company.id).then(restored => {
          setCompanies(prev => prev.map(c => c.id === company.id ? restored : c))
          if (wasSelected) {
            onSelectedRemoved?.(company.id)
            onRenamed?.(company.id, restored.name)
          }
        }).catch(() => notify('error', t("تعذر التراجع عن التعديل.")))
      }, 'success')
      setError(null)
      const next = companies.map(c => c.id === company.id ? archivedCompany : c)
      setCompanies(next)
      afterRemoval(company.id, next)
      // The archived card (and its focused Archive button) leaves
      // the active list; land on the create toggle.
      requestAnimationFrame(() => createToggleRef.current?.focus())
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل التنفيذ")), retry: true })
    } finally { setBusyId(null) }
  }

  // TRUE hard delete: confirm is mandatory, wording says permanent
  // and points at archive as the reversible alternative. The row is
  // gone afterwards — it must not reappear in the archived list.
  const handleDeleteCompany = async (company: CompanyPublic) => {
    if (busyId) return
    if (!window.confirm(
      `${t("حذف الشركة نهائيًا")}: ${company.name}\n` +
      `${t("سيتم حذف الشركة وكل بياناتها نهائيًا ولا يمكن استعادتها. الأرشفة تبقي البيانات ويمكن التراجع عنها.")}\n` +
      t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."),
    )) return
    setBusyId(company.id)
    try {
      await deleteCompany(company.id)
      requestCountsRefresh()
      notify('success', t("تم حذف الشركة نهائيًا"))
      setError(null)
      const next = companies.filter(c => c.id !== company.id)
      setCompanies(next)
      afterRemoval(company.id, next)
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل التنفيذ")), retry: true })
    } finally { setBusyId(null) }
  }

  const handleRestoreCompany = async (company: CompanyPublic) => {
    if (busyId) return
    setBusyId(company.id)
    try {
      const restored = await restoreCompany(company.id)
      notify('success', `${t("شركة")}: ${restored.name}`)
      setError(null)
      setCompanies(prev => prev.map(c => c.id === company.id ? restored : c))
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل التنفيذ")), retry: true })
    } finally { setBusyId(null) }
  }

  const handleLeaveCompany = async (company: CompanyPublic) => {
    if (busyId) return
    if (!window.confirm(`${t("مغادرة الشركة")}: ${company.name}\n${t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء.")}`)) return
    setBusyId(company.id)
    try {
      await leaveCompany(company.id)
      notify('success', `${t("شركة")}: ${company.name}`)
      setError(null)
      const next = companies.filter(c => c.id !== company.id)
      setCompanies(next)
      afterRemoval(company.id, next)
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل مغادرة الشركة")), retry: true })
    } finally { setBusyId(null) }
  }

  if (loading && companies.length === 0) {
    return <SkeletonCards />
  }

  const renderCompany = (company: CompanyPublic) => {
    const role = company.my_role || 'viewer'
    const isOwner = role === 'owner'
    // Controls come from the server permission matrix only, never
    // re-derived from my_role (admin+ may delete/archive; member and
    // viewer must not even see the buttons).
    const perm = (key: string, flag?: boolean) =>
      flag ?? company.permissions?.[key] ?? false
    const canEdit = perm('can_update_company', company.can_update_company)
    const canArchive = perm('can_archive_company')
    const canDelete = perm('can_delete_company', company.can_delete_company)
    const isArchived = company.status === 'archived'
    const isSelected = !isArchived && selectedCompanyId === company.id
    const busy = busyId === company.id
    return (
      <div key={company.id}
        className={`company-card${isSelected ? ' company-card-selected' : ''}${isArchived ? ' company-card-archived' : ''}`}
        aria-current={isSelected || undefined}>
        {editingId === company.id ? (
          <div className="company-edit-form"
            onKeyDown={(e) => { if (e.key === 'Escape') setEditingId(null) }}>
            <div className="form-group">
              <label htmlFor={`company-edit-name-${company.id}`}>{t("اسم الشركة")}</label>
              <input
                id={`company-edit-name-${company.id}`}
                type="text"
                autoFocus
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label htmlFor={`company-edit-desc-${company.id}`}>{t("وصف الشركة")}</label>
              <textarea
                id={`company-edit-desc-${company.id}`}
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
                rows={2}
              />
            </div>
            <div className="company-actions">
              <button className="btn btn-success" disabled={busy} onClick={() => handleUpdateCompany(company.id)}>
                {t("حفظ")}
              </button>
              <button className="btn btn-secondary" disabled={busy} onClick={() => setEditingId(null)}>
                {t("إلغاء")}
              </button>
            </div>
          </div>
        ) : (
          <div className="company-card-content">
            <div className="company-info">
              <h3>{company.name}</h3>
              {company.description && <p className="company-desc">{company.description}</p>}
              <div className="company-badges">
                <span className={`status-badge status-${company.status}`}>
                  {isArchived ? t("مؤرشفة") : company.status === 'active' ? t("نشطة") : company.status}
                </span>
                <span className="status-badge company-role-badge">
                  {ROLE_LABEL[role] ? t(ROLE_LABEL[role]) : role}
                </span>
                {isSelected && <span className="status-badge company-selected-badge">✓</span>}
              </div>
              {isArchived && (
                <p className="company-desc">
                  {t("الشركة مؤرشفة ومجمدة. ألغِ أرشفتها لإجراء تغييرات.")}
                </p>
              )}
            </div>
            <div className="company-actions">
              {!isArchived && (
                <button className="btn btn-primary" disabled={busy} onClick={() => onSelect?.(company.id)}>
                  {t("فتح الشركة")}
                </button>
              )}
              {canEdit && !isArchived && (
                <button
                  className="btn btn-secondary"
                  data-company-edit={company.id}
                  disabled={busy}
                  onClick={() => {
                    setEditingId(company.id)
                    setEditName(company.name)
                    setEditDesc(company.description || '')
                  }}
                >
                  {t("تعديل")}
                </button>
              )}
              {canArchive && !isArchived && (
                <button
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={() => handleArchiveCompany(company)}
                >
                  {t("أرشفة")}
                </button>
              )}
              {canEdit && isArchived && (
                <button
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={() => handleRestoreCompany(company)}
                >
                  {t("إلغاء الأرشفة")}
                </button>
              )}
              {canDelete && (
                <button
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={() => handleDeleteCompany(company)}
                >
                  {t("حذف الشركة نهائيًا")}
                </button>
              )}
              {!isOwner && !isArchived && (
                <button
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={() => handleLeaveCompany(company)}
                >
                  {t("مغادرة الشركة")}
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    )
  }

  return (
    <section className="section companies-section">
      <div className="section-header">
        <h2>{t("الشركات")}</h2>
        <div className="companies-header-actions">
          {archived.length > 0 && (
            <button type="button" className="btn btn-secondary" aria-expanded={showArchived}
              onClick={() => setShowArchived(v => !v)}>
              {showArchived ? t("إخفاء") : t("إظهار المؤرشفة")} ({archived.length})
            </button>
          )}
          <button type="button" ref={createToggleRef} aria-expanded={showCreateForm} className="btn btn-secondary" onClick={() => setShowCreateForm(!showCreateForm)}>
            {showCreateForm ? t("إلغاء") : t("إنشاء شركة جديدة")}
          </button>
        </div>
      </div>

      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error.msg}</span>
          {error.retry && <button type="button" className="btn btn-secondary btn-sm" onClick={() => loadCompanies()}>{t("إعادة المحاولة")}</button>}
        </div>
      )}

      {showCreateForm && (
        <form className="card company-create-form" onSubmit={(e) => { e.preventDefault(); handleCreateCompany() }}
          onKeyDown={(e) => { if (e.key === 'Escape') closeCreateForm() }}>
          <h3>{t("إنشاء شركة جديدة")}</h3>
          <div className="form-group">
            <label htmlFor="company-name">{t("اسم الشركة")}</label>
            <input
              id="company-name"
              type="text"
              autoFocus
              value={newCompanyName}
              maxLength={255}
              onChange={(e) => setNewCompanyName(e.target.value)}
              placeholder={t("اسم الشركة")}
            />
          </div>
          <div className="form-group">
            <label htmlFor="company-desc">{t("وصف الشركة")}</label>
            <textarea
              id="company-desc"
              value={newCompanyDesc}
              maxLength={5000}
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

      {hasLoaded && !loading && !error && active.length === 0 && (
        <div className="empty-state">
          {/* Archived-only is not "no companies": say so, and point
              at the Show archived toggle above (sweep 2026-12-28). */}
          <p>{archived.length > 0
            ? t("لا توجد شركات نشطة. كل شركاتك مؤرشفة — أظهرها من الزر أعلاه لإلغاء أرشفتها أو حذفها.")
            : t("لا توجد شركات. أنشئ شركة جديدة أولاً.")}</p>
        </div>
      )}

      {active.length > 0 && (
        <div className="companies-list">
          {active.map(renderCompany)}
        </div>
      )}

      {showArchived && archived.length > 0 && (
        <>
          <h3 className="companies-archived-title">{t("مؤرشفة")}</h3>
          <div className="companies-list">
            {archived.map(renderCompany)}
          </div>
        </>
      )}
    </section>
  )
}
