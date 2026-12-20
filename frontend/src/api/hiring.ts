import { apiFetch } from './auth'
import { t } from '../i18n'

export interface HiringRequestCreate {
  title: string
  role_needed: string
  department_id?: string
  justification?: string
}

export interface HiringRequestUpdate {
  title?: string
  role_needed?: string
  department_id?: string
  justification?: string
}

export interface HiringRequestPropose {
  proposed_name?: string
  proposed_system_prompt?: string
  proposed_rank?: string
}

export interface HiringRequestPublic {
  id: string
  company_id: string
  requested_by_employee_id: string | null
  title: string
  role_needed: string
  department_id: string | null
  justification: string | null
  proposed_name: string | null
  proposed_system_prompt: string | null
  proposed_rank: string | null
  status: string
  approved_employee_id: string | null
  created_by_user_id: string
  created_at: string
  updated_at: string
}

export async function listHiringRequests(companyId: string, statusFilter?: string): Promise<HiringRequestPublic[]> {
  const url = statusFilter
    ? `/hiring/requests?company_id=${companyId}&status_filter=${statusFilter}`
    : `/hiring/requests?company_id=${companyId}`
  const response = await apiFetch(url)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل طلبات التوظيف"))
  }
  return response.json()
}

export async function createHiringRequest(companyId: string, data: HiringRequestCreate): Promise<HiringRequestPublic> {
  const response = await apiFetch(`/hiring/requests?company_id=${companyId}`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إنشاء طلب التوظيف"))
  }
  return response.json()
}

export async function getHiringRequest(companyId: string, hrId: string): Promise<HiringRequestPublic> {
  const response = await apiFetch(`/hiring/requests/${hrId}?company_id=${companyId}`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل طلب التوظيف"))
  }
  return response.json()
}

export async function updateHiringRequest(companyId: string, hrId: string, data: HiringRequestUpdate): Promise<HiringRequestPublic> {
  const response = await apiFetch(`/hiring/requests/${hrId}?company_id=${companyId}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحديث طلب التوظيف"))
  }
  return response.json()
}

export async function proposeHiringRequest(companyId: string, hrId: string): Promise<HiringRequestPublic> {
  const response = await apiFetch(`/hiring/requests/${hrId}/propose?company_id=${companyId}`, {
    method: 'POST',
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إنشاء المقترح"))
  }
  return response.json()
}

export async function approveHiringRequest(companyId: string, hrId: string): Promise<HiringRequestPublic> {
  const response = await apiFetch(`/hiring/requests/${hrId}/approve?company_id=${companyId}`, {
    method: 'POST',
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل الموافقة على طلب التوظيف"))
  }
  return response.json()
}

export async function rejectHiringRequest(companyId: string, hrId: string): Promise<HiringRequestPublic> {
  const response = await apiFetch(`/hiring/requests/${hrId}/reject?company_id=${companyId}`, {
    method: 'POST',
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل رفض طلب التوظيف"))
  }
  return response.json()
}

export async function deleteHiringRequest(companyId: string, hrId: string): Promise<void> {
  const response = await apiFetch(`/hiring/requests/${hrId}?company_id=${companyId}`, {
    method: 'DELETE',
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل حذف طلب التوظيف"))
  }
}