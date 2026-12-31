import { useState, useEffect, useMemo, useRef } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import { copyText } from '../shared/clipboard'
import { useModalFocus } from '../shared/modalFocus'
import {
  listMembers,
  createInvite,
  listInvites,
  revokeInvite,
  joinByInvite,
  updateMemberRole,
  removeMember,
  leaveCompany,
  listMembershipEvents,
  MemberPublic,
  MemberListResponse,
  InviteCreate,
  InvitePublic,
  MembershipEventPublic,
} from '../api/collab'
import { t, formatDateTime, formatDate } from '../i18n'

const ROLE_LABELS: Record<string, string> = {
  owner: "مالك",
  admin: "مشرف",
  member: "عضو",
  viewer: "مشاهد",
}

const ROLE_OPTIONS = [
  { value: 'admin', label: "مشرف" },
  { value: 'member', label: "عضو" },
  { value: 'viewer', label: "مشاهد" },
]

const EVENT_TYPE_LABELS: Record<string, string> = {
  invite_created: "إنشاء دعوة",
  invite_revoked: "إلغاء دعوة",
  member_joined: "انضمام عضو",
  member_left: "مغادرة عضو",
  member_removed: "إزالة عضو",
  member_role_changed: "تغيير دور عضو",
}

interface TeamSectionProps {
  companyId: string
}

export function TeamSection({ companyId }: TeamSectionProps) {
  const [members, setMembers] = useState<MemberPublic[]>([])
  const [myRole, setMyRole] = useState<string>('')
  const [invites, setInvites] = useState<InvitePublic[]>([])
  const [events, setEvents] = useState<MembershipEventPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const seqRef = useRef(0)

  // Invite form state
  const [showInviteForm, setShowInviteForm] = useState(false)
  const [inviteRole, setInviteRole] = useState('member')
  // Kept as text so the field can be cleared while typing; a numeric
  // state snapped a cleared field to 0 and typing then made "05"
  // (real-use sweep 2026-12-31 07:54). Validated on create.
  const [inviteExpiryHours, setInviteExpiryHours] = useState('72')
  const [inviteMaxUses, setInviteMaxUses] = useState('1')
  const [inviteError, setInviteError] = useState<string | null>(null)
  const [newInviteCode, setNewInviteCode] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  // Join by code state
  const [joinCode, setJoinCode] = useState('')
  const [joinError, setJoinError] = useState<string | null>(null)
  const [joinSuccess, setJoinSuccess] = useState(false)

  // Leave company state
  const [leaveConfirm, setLeaveConfirm] = useState(false)
  const [leaveError, setLeaveError] = useState<string | null>(null)

  // Role change state
  const [roleChanges, setRoleChanges] = useState<Record<string, string>>({})

  // Member remove state
  const [removeConfirm, setRemoveConfirm] = useState<{ userId: string; name: string } | null>(null)

  const loadData = async () => {
    const seq = ++seqRef.current
    const forCompany = companyId
    setLoading(true)
    const [membersData, invitesData, eventsData] = await Promise.allSettled([
      listMembers(forCompany),
      listInvites(forCompany),
      listMembershipEvents(forCompany),
    ])
    if (seqRef.current !== seq) return
    if (membersData.status === 'fulfilled') {
      setMembers(membersData.value.members)
      setMyRole(membersData.value.my_role)
    }
    if (invitesData.status === 'fulfilled') setInvites(invitesData.value)
    if (eventsData.status === 'fulfilled') setEvents(eventsData.value)
    const failed = [membersData, invitesData, eventsData].some(r => r.status === 'rejected')
    setError(failed ? t("فشل تحميل البيانات") : null)
    setLoading(false)
  }

  useEffect(() => {
    seqRef.current += 1
    setMembers([]); setInvites([]); setEvents([]); setMyRole('')
    loadData()
  }, [companyId])

  const inviteOverlayRef = useModalFocus(showInviteForm)

  // Escape closes the invite dialog like the other sections' modals.
  useEffect(() => {
    if (!showInviteForm) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setShowInviteForm(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [showInviteForm])

  const handleCreateInvite = async () => {
    const expiryHours = Number(inviteExpiryHours)
    const maxUses = Number(inviteMaxUses)
    if (!Number.isInteger(expiryHours) || expiryHours < 1 || expiryHours > 8760) {
      setInviteError(t("القيمة يجب أن تكون بين {min} و{max}.", { min: 1, max: 8760 }))
      document.getElementById('invite-expiry')?.focus()
      return
    }
    if (!Number.isInteger(maxUses) || maxUses < 1 || maxUses > 100) {
      setInviteError(t("القيمة يجب أن تكون بين {min} و{max}.", { min: 1, max: 100 }))
      document.getElementById('invite-max-uses')?.focus()
      return
    }
    try {
      setInviteError(null)
      const data: InviteCreate = {
        role: inviteRole,
        expiry_hours: expiryHours,
        max_uses: maxUses,
      }
      const result = await createInvite(companyId, data)
      notify('success', t("تم إنشاء الدعوة"))
      setInvites(prev => [result.invite, ...prev.filter(i => i.id !== result.invite.id)])
      setNewInviteCode(result.code)
      setShowInviteForm(false)
      setInviteRole('member')
      setInviteExpiryHours('72')
      setInviteMaxUses('1')
    } catch (err) {
      setInviteError(friendlyError(err, t("فشل إنشاء الدعوة")))
    }
  }

  const handleRevokeInvite = async (inviteId: string, email?: string) => {
    if (!window.confirm(`${t("إلغاء الدعوة")}${email ? `: ${email}` : ''}\n${t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء.")}`)) return
    try {
      await revokeInvite(companyId, inviteId)
      setInvites(prev => prev.filter(i => i.id !== inviteId))
    } catch (err) {
      setError(friendlyError(err, t("فشل إلغاء الدعوة")))
    }
  }

  const handleJoinByCode = async () => {
    if (!joinCode.trim()) {
      // Mega hunt cycle 7: empty/whitespace code silently did nothing.
      setJoinSuccess(false)
      setJoinError(t("أدخل كود الدعوة"))
      document.getElementById('join-code')?.focus()
      return
    }
    try {
      setJoinError(null)
      await joinByInvite(joinCode.trim())
      setJoinCode('')
      setJoinSuccess(true)
      setTimeout(() => setJoinSuccess(false), 3000)
      loadData()
    } catch (err) {
      setJoinError(friendlyError(err, t("فشل الانضمام")))
    }
  }

  const handleLeaveCompany = async () => {
    try {
      setLeaveError(null)
      await leaveCompany(companyId)
      // The parent App will handle redirect after leaving
      window.location.reload()
    } catch (err) {
      setLeaveError(friendlyError(err, t("فشل مغادرة الشركة")))
    }
  }

  const handleRoleChange = async (userId: string, newRole: string) => {
    try {
      const updated = await updateMemberRole(companyId, userId, newRole)
      setMembers(prev => prev.map(m => m.user_id === userId ? updated : m))
      setRoleChanges(prev => ({ ...prev, [userId]: newRole }))
    } catch (err) {
      setError(friendlyError(err, t("فشل تغيير الدور")))
      // Revert local change
      setRoleChanges(prev => {
        const next = { ...prev }
        delete next[userId]
        return next
      })
    }
  }

  const handleRemoveMember = async (userId: string) => {
    try {
      await removeMember(companyId, userId)
      setMembers(prev => prev.filter(m => m.user_id !== userId))
      setRemoveConfirm(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل إزالة العضو")))
    }
  }

  const copyCode = async () => {
    if (!newInviteCode) return
    if (await copyText(newInviteCode)) {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const ROLE_COLORS: Record<string, string> = {
    owner: '#0b1420',
    admin: '#0e7490',
    member: '#146c43',
    viewer: '#96600a',
  }

  const getRoleColor = (role: string): string => {
    return ROLE_COLORS[role] || '#64748b'
  }

  const canManageMember = (memberRole: string): boolean => {
    if (myRole === 'owner') return true
    if (myRole === 'admin') {
      return memberRole === 'member' || memberRole === 'viewer'
    }
    return false
  }

  const canRemoveMember = (memberRole: string): boolean => {
    if (myRole === 'owner') return true
    if (myRole === 'admin') {
      return memberRole === 'member' || memberRole === 'viewer'
    }
    return false
  }

  if (loading && members.length === 0) {
    return <div className="section-loading">{t("جاري التحميل...")}</div>
  }

  return (
    <section className="section team-section">
      <div className="section-header">
        <h2>{t("الفريق")}</h2>
      </div>

      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadData}>{t("إعادة المحاولة")}</button>
        </div>
      )}

      {/* Members Table */}
      <div className="card" style={{ marginBottom: 'var(--spacing-lg)' }}>
        <h3>{t("الأعضاء")}</h3>
        {members.length === 0 && !loading && !error ? (
          <p className="empty-state">{t("لا يوجد أعضاء")}</p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="members-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
              <thead>
                <tr style={{ textAlign: 'right', borderBottom: '2px solid var(--color-border)' }}>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الاسم / البريد")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الدور")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("تاريخ الانضمام")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("إجراءات")}</th>
                </tr>
              </thead>
              <tbody>
                {members.map((member) => {
                  const currentRole = roleChanges[member.user_id] || member.role
                  const canManage = canManageMember(currentRole)
                  const canRemove = canRemoveMember(currentRole)
                  // Find current user's membership to compare
                  const currentUserMembership = members.find(m => m.role === myRole && m.user_id === member.user_id)
                  // For owner, check if this member is the owner
                  const isOwnerMember = member.role === 'owner'
                  // Check if this member is the current user (by finding the membership with my_role)
                  const currentUser = members.find(m => m.role === myRole)
                  const isSelf = currentUser && member.user_id === currentUser.user_id
                  return (
                    <tr key={member.id} style={{ borderBottom: '1px solid var(--color-border)' }}>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        <div>
                          <strong>{member.name || member.email.split('@')[0]}</strong>
                          <br />
                          <span className="member-email" dir="ltr" title={member.email}>
                            {member.email}
                          </span>
                        </div>
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        {canManage && !isSelf ? (
                          <select
                            value={currentRole}
                            onChange={e => handleRoleChange(member.user_id, e.target.value)}
                            style={{
                              padding: 'var(--spacing-xs) var(--spacing-sm)',
                              border: '1px solid var(--color-border)',
                              borderRadius: 'var(--border-radius)',
                              fontSize: '0.875rem',
                              backgroundColor: 'var(--color-bg-primary)',
                              color: 'var(--color-text-primary)',
                              minWidth: '120px',
                            }}
                          >
                            {ROLE_OPTIONS.map(opt => (
                              <option key={opt.value} value={opt.value}>
                                {t(opt.label)}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className="status-badge" style={{ backgroundColor: getRoleColor(currentRole), color: '#fff' }}>
                            {ROLE_LABELS[currentRole] ? t(ROLE_LABELS[currentRole]) : currentRole}
                          </span>
                        )}
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)', whiteSpace: 'nowrap' }}>
                        {formatDate(member.created_at)}
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        <div style={{ display: 'flex', gap: 'var(--spacing-xs)', justifyContent: 'flex-end' }}>
                          {canRemove && !isSelf && (
                            <button
                              className="btn btn-danger"
                              onClick={() => setRemoveConfirm({ userId: member.user_id, name: member.name || member.email })}
                              style={{ padding: 'var(--spacing-xs) var(--spacing-sm)', fontSize: '0.82rem' }}
                            >
                              {t("إزالة")}
                            </button>
                          )}
                          {isSelf && member.role === 'owner' && (
                            <span style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', paddingTop: 'var(--spacing-xs)' }}>
                              {t("(لا يمكن الإزالة)")}
                            </span>
                          )}
                          {canManage && isSelf && (
                            <span style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', paddingTop: 'var(--spacing-xs)' }}>
                              {t("(لا يمكن تغيير دورك)")}
                            </span>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create Invite Form */}
      <div className="card" style={{ marginBottom: 'var(--spacing-lg)' }}>
        <div className="section-header">
          <h3>{t("الدعوات")}</h3>
          {myRole === 'owner' || myRole === 'admin' ? (
            <button className="btn btn-primary" onClick={() => setShowInviteForm(true)}>
              {t("إنشاء دعوة جديدة")}
            </button>
          ) : null}
        </div>

        {showInviteForm && (
          <div ref={inviteOverlayRef} className="modal-overlay" onClick={() => setShowInviteForm(false)} role="dialog" aria-modal="true" aria-label={t("إنشاء دعوة جديدة")}>
            <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '500px' }}>
              <h3>{t("إنشاء دعوة جديدة")}</h3>
              {inviteError && <div className="error-message small" role="alert">{inviteError}</div>}
              <div className="form-group">
                <label htmlFor="invite-role">{t("الدور")}</label>
                <select
                  id="invite-role"
                  value={inviteRole}
                  onChange={e => setInviteRole(e.target.value)}
                  style={{ width: '100%' }}
                >
                  <option value="admin">{t("مشرف")}</option>
                  <option value="member">{t("عضو")}</option>
                  <option value="viewer">{t("مشاهد")}</option>
                </select>
              </div>
              <div className="form-group">
                <label htmlFor="invite-expiry">{t("انتهاء الصلاحية (ساعات)")}</label>
                <input
                  id="invite-expiry"
                  type="number"
                  min="1"
                  max="8760"
                  value={inviteExpiryHours}
                  onChange={e => setInviteExpiryHours(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label htmlFor="invite-max-uses">{t("الحد الأقصى للاستخدام")}</label>
                <input
                  id="invite-max-uses"
                  type="number"
                  min="1"
                  max="100"
                  value={inviteMaxUses}
                  onChange={e => setInviteMaxUses(e.target.value)}
                />
              </div>
              <div className="modal-actions">
                <button className="btn btn-secondary" onClick={() => setShowInviteForm(false)}>{t("إلغاء")}</button>
                <button className="btn btn-primary" onClick={handleCreateInvite}>{t("إنشاء")}</button>
              </div>
            </div>
          </div>
        )}

        {/* New invite code display */}
        {newInviteCode && (
          <div className="invite-code-display" style={{
            backgroundColor: '#f0fdf4',
            border: '1px solid var(--color-success)',
            borderRadius: 'var(--border-radius)',
            padding: 'var(--spacing-md)',
            marginBottom: 'var(--spacing-md)',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--spacing-sm)' }}>
              <strong style={{ color: 'var(--color-success)' }}>{t("تم إنشاء الدعوة! انسخ الكود الآن:")}</strong>
            </div>
            <div style={{ display: 'flex', gap: 'var(--spacing-sm)', alignItems: 'center', flexWrap: 'wrap' }}>
              <code style={{
                flex: 1,
                backgroundColor: 'var(--color-bg-primary)',
                padding: 'var(--spacing-sm)',
                borderRadius: 'var(--border-radius)',
                fontSize: '0.875rem',
                wordBreak: 'break-all',
                direction: 'ltr',
                textAlign: 'left',
              }}>
                {newInviteCode}
              </code>
              <button
                className={copied ? 'btn btn-success' : 'btn btn-secondary'}
                onClick={copyCode}
                style={{ padding: 'var(--spacing-xs) var(--spacing-sm)', whiteSpace: 'nowrap' }}
              >
                {copied ? t("✓ تم النسخ") : t("نسخ الكود")}
              </button>
            </div>
            <p style={{ fontSize: '0.82rem', color: 'var(--color-warning)', marginTop: 'var(--spacing-xs)' }}>
              {t("هذا الكود يظهر مرة واحدة فقط. احفظه في مكان آمن.")}
            </p>
            <button className="btn btn-secondary" onClick={() => setNewInviteCode(null)} style={{ marginTop: 'var(--spacing-sm)' }}>
              {t("إغلاق")}
            </button>
          </div>
        )}

        {/* Invites List */}
        {invites.length === 0 && !showInviteForm && !newInviteCode && (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>
            {t("لا توجد دعوات نشطة")}
          </p>
        )}

        {invites.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
            {invites.filter(Boolean).map((invite) => (
              <div key={invite.id} className="invite-card" style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 'var(--spacing-sm)',
                padding: 'var(--spacing-md)',
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--border-radius)',
                background: invite.revoked ? 'var(--color-bg-secondary)' : 'var(--color-bg-primary)',
                opacity: invite.revoked ? 0.6 : 1,
              }}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-xs)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                    <strong>{ROLE_LABELS[invite.role] ? t(ROLE_LABELS[invite.role]) : invite.role}</strong>
                    <span className={`status-badge ${invite.revoked ? 'status-error' : 'status-completed'}`} style={{ fontSize: '0.82rem' }}>
                      {invite.revoked ? t("ملغاة") : t("نشطة")}
                    </span>
                    {invite.use_count > 0 && (
                      <span className="status-badge status-warning" style={{ fontSize: '0.82rem' }}>
                        {t("مستخدمة")}{invite.use_count}/{invite.max_uses}
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                    {t("تنتهي:")} {formatDateTime(invite.expires_at)}
                    {invite.revoked && <span style={{ marginInlineStart: 'var(--spacing-sm)' }}>{t("| ملغاة")}</span>}
                  </div>
                </div>
                {!invite.revoked && (myRole === 'owner' || myRole === 'admin') && (
                  <button
                    className="btn btn-danger"
                    onClick={() => handleRevokeInvite(invite.id, ROLE_LABELS[invite.role] ? t(ROLE_LABELS[invite.role]) : invite.role)}
                    style={{ padding: 'var(--spacing-xs) var(--spacing-sm)', fontSize: '0.82rem' }}
                  >
                    {t("إلغاء الدعوة")}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Join by Code */}
      <div className="card" style={{ marginBottom: 'var(--spacing-lg)' }}>
        <h3>{t("الانضمام عبر الكود")}</h3>
        <div style={{ display: 'flex', gap: 'var(--spacing-sm)', flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div className="form-group" style={{ flex: 1, minWidth: '250px' }}>
            <label htmlFor="join-code">{t("كود الدعوة")}</label>
            <input
              id="join-code"
              type="text"
              value={joinCode}
              onChange={e => setJoinCode(e.target.value)}
              placeholder={t("أدخل كود الدعوة")}
              dir="ltr"
              style={{ textAlign: 'left' }}
            />
          </div>
          <button className="btn btn-primary" onClick={handleJoinByCode} style={{ whiteSpace: 'nowrap' }}>
            {t("انضمام")}
          </button>
        </div>
        {joinError && <div className="error-message small" style={{ marginTop: 'var(--spacing-sm)' }}>{joinError}</div>}
        {joinSuccess && <div className="error-message small" style={{ marginTop: 'var(--spacing-sm)', borderLeftColor: 'var(--color-success)' }}>{t("تم الانضمام بنجاح!")}</div>}
      </div>

      {/* Leave Company */}
      {(myRole !== 'owner') && (
        <div className="card" style={{ marginBottom: 'var(--spacing-lg)' }}>
          <h3>{t("مغادرة الشركة")}</h3>
          {leaveConfirm ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)', alignItems: 'flex-start' }}>
              <p>{t("هل أنت متأكد من مغادرة هذه الشركة؟")}</p>
              <div style={{ display: 'flex', gap: 'var(--spacing-sm)' }}>
                <button className="btn btn-danger" onClick={handleLeaveCompany}>{t("نعم، غادر")}</button>
                <button className="btn btn-secondary" onClick={() => setLeaveConfirm(false)}>{t("إلغاء")}</button>
              </div>
              {leaveError && <div className="error-message small">{leaveError}</div>}
            </div>
          ) : (
            <button className="btn btn-danger" onClick={() => setLeaveConfirm(true)}>{t("مغادرة الشركة")}</button>
          )}
        </div>
      )}

      {/* Membership Events (Admin+) */}
      {(myRole === 'owner' || myRole === 'admin') && (
        <div className="card">
          <h3>{t("سجل أحداث العضوية")}</h3>
          {events.length === 0 ? (
            <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>
              {t("لا توجد أحداث")}
            </p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
                <thead>
                  <tr style={{ textAlign: 'right', borderBottom: '2px solid var(--color-border)' }}>
                    <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("نوع الحدث")}</th>
                    <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("التفاصيل")}</th>
                    <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الفاعل")}</th>
                    <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الوقت")}</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((event) => (
                    <tr key={event.id} style={{ borderBottom: '1px solid var(--color-border)' }}>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        <span className="status-badge status-warning" style={{ fontSize: '0.82rem' }}>
                          {EVENT_TYPE_LABELS[event.event_type] ? t(EVENT_TYPE_LABELS[event.event_type]) : event.event_type}
                        </span>
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)', maxWidth: '300px' }}>
                        {event.detail || '-'}
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        {event.actor_user_id.slice(0, 8)}...
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)', whiteSpace: 'nowrap' }}>
                        {formatDateTime(event.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  )
}