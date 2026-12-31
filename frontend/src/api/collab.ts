import { authFetch, getAccessToken } from './auth'
import { t } from '../i18n'
export interface MemberPublic {
  id: string
  user_id: string
  email: string
  name: string | null
  role: string
  invited_by: string | null
  created_at: string
  updated_at: string
}

export interface MemberListResponse {
  members: MemberPublic[]
  my_role: string
}

export interface InviteCreate {
  role: string
  expiry_hours: number
  max_uses: number
}

export interface InvitePublic {
  id: string
  company_id: string
  role: string
  created_by: string
  expires_at: string
  max_uses: number
  use_count: number
  revoked: boolean
  created_at: string
}

export interface InviteCreateResponse {
  invite: InvitePublic
  code: string
}

export interface JoinInviteRequest {
  code: string
}

export interface MemberUpdate {
  role: string
}

export interface MembershipEventPublic {
  id: string
  company_id: string
  actor_user_id: string
  target_user_id: string | null
  event_type: string
  detail: string | null
  created_at: string
}

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
  }
}

export async function listMembers(companyId: string): Promise<MemberListResponse> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/members`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل الأعضاء"))
  }

  return response.json()
}

export async function createInvite(companyId: string, data: InviteCreate): Promise<InviteCreateResponse> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/invites`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إنشاء الدعوة"))
  }

  return response.json()
}

export async function listInvites(companyId: string): Promise<InvitePublic[]> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/invites`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل الدعوات"))
  }

  return response.json()
}

export async function revokeInvite(companyId: string, inviteId: string): Promise<InvitePublic> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/invites/${inviteId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إلغاء الدعوة"))
  }

  return response.json()
}

export async function joinByInvite(code: string): Promise<MemberPublic> {
  const response = await authFetch(`${API_BASE}/companies/invites/join`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify({ code }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل الانضمام"))
  }

  return response.json()
}

export async function updateMemberRole(companyId: string, userId: string, role: string): Promise<MemberPublic> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/members/${userId}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify({ role }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحديث الدور"))
  }

  return response.json()
}

export async function removeMember(companyId: string, userId: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/members/${userId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إزالة العضو"))
  }
}

export async function leaveCompany(companyId: string): Promise<{ success: boolean; message: string }> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/leave`, {
    method: 'POST',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل مغادرة الشركة"))
  }

  return response.json()
}

export async function listMembershipEvents(companyId: string, limit = 100, offset = 0): Promise<MembershipEventPublic[]> {
  const response = await authFetch(`${API_BASE}/companies/${companyId}/membership-events?limit=${limit}&offset=${offset}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل أحداث العضوية"))
  }

  return response.json()
}