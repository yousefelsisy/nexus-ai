import { authFetch, getAccessToken } from './auth'
import { t } from '../i18n'
export type MemoryScope = 'company' | 'employee' | 'task' | 'user'

export interface MemoryPublic {
  id: string
  owner_user_id: string
  company_id: string | null
  employee_id: string | null
  task_id: string | null
  scope: MemoryScope
  title: string
  content: string
  pinned: boolean
  archived: boolean
  expires_at: string | null
  source: string
  created_at: string
  updated_at: string
}

export interface MemoryCreate {
  title: string
  content: string
  scope: MemoryScope
  company_id?: string | null
  employee_id?: string | null
  task_id?: string | null
  pinned?: boolean
}

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error?.error?.message || error.detail || t("حدث خطأ"))
  }
  return response.json()
}

export interface MemoryFilters {
  scope?: string
  company_id?: string
  employee_id?: string
  include_archived?: boolean
}

export async function listMemories(filters: MemoryFilters = {}): Promise<MemoryPublic[]> {
  const params = new URLSearchParams()
  if (filters.scope) params.set('scope', filters.scope)
  if (filters.company_id) params.set('company_id', filters.company_id)
  if (filters.employee_id) params.set('employee_id', filters.employee_id)
  if (filters.include_archived) params.set('include_archived', 'true')
  const qs = params.toString()
  return handle(await authFetch(`${API_BASE}/memory${qs ? `?${qs}` : ''}`, { headers: getHeaders() }))
}

export async function searchMemories(q: string, companyId?: string): Promise<MemoryPublic[]> {
  const params = new URLSearchParams({ q })
  if (companyId) params.set('company_id', companyId)
  const data = await handle<{ results: MemoryPublic[]; total: number }>(
    await authFetch(`${API_BASE}/memory/search?${params.toString()}`, { headers: getHeaders() }),
  )
  return data.results
}

export async function createMemory(data: MemoryCreate): Promise<MemoryPublic> {
  return handle(
    await authFetch(`${API_BASE}/memory`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify(data),
    }),
  )
}

export async function updateMemory(
  id: string,
  data: Partial<{ title: string; content: string; pinned: boolean; archived: boolean }>,
): Promise<MemoryPublic> {
  return handle(
    await authFetch(`${API_BASE}/memory/${id}`, {
      method: 'PATCH',
      headers: getHeaders(),
      body: JSON.stringify(data),
    }),
  )
}

export async function deleteMemory(id: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/memory/${id}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })
  if (!response.ok) throw new Error(t("فشل حذف الذاكرة"))
}

export async function togglePinMemory(id: string, pinned: boolean): Promise<MemoryPublic> {
  return handle(
    await authFetch(`${API_BASE}/memory/${id}/pin?pinned=${pinned}`, {
      method: 'POST',
      headers: getHeaders(),
    }),
  )
}

export async function runRetention(companyId?: string): Promise<{ processed: number }> {
  return handle(
    await authFetch(`${API_BASE}/memory/retention/run`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ company_id: companyId || null, policy: 'archive' }),
    }),
  )
}
