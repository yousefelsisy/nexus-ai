import { authFetch, getAccessToken } from './auth'
export interface ApprovalRequest {
  id: string
  company_id: string
  task_id: string | null
  approval_type: string
  status: string
  reason: string | null
  requested_at: string
  reviewed_at: string | null
}

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

export async function listApprovals(companyId: string): Promise<ApprovalRequest[]> {
  const r = await authFetch(`${API_BASE}/approvals?company_id=${companyId}`, { headers: getHeaders() })
  if (!r.ok) throw new Error('Failed to list approvals')
  return r.json()
}

export async function approveRequest(companyId: string, id: string): Promise<ApprovalRequest> {
  const r = await authFetch(`${API_BASE}/approvals/${id}/approve?company_id=${companyId}`, {
    method: 'POST', headers: getHeaders(), body: JSON.stringify({}),
  })
  if (!r.ok) throw new Error('Failed to approve')
  return r.json()
}

export async function rejectRequest(companyId: string, id: string, reason: string): Promise<ApprovalRequest> {
  const r = await authFetch(`${API_BASE}/approvals/${id}/reject?company_id=${companyId}`, {
    method: 'POST', headers: getHeaders(), body: JSON.stringify({ reason }),
  })
  if (!r.ok) throw new Error('Failed to reject')
  return r.json()
}
