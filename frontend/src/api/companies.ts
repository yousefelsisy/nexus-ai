import { authFetch, getAccessToken } from './auth'
export interface CompanyPublic {
  id: string
  name: string
  description: string | null
  status: string
  monthly_budget_usd?: number | null
  current_month_costs_usd?: number
  total_costs_usd?: number
  created_at: string
  updated_at: string
  /** owner | admin | member | viewer. */
  my_role: string
  /** Server permission matrix: show controls only from these flags. */
  permissions?: Record<string, boolean>
  can_delete_company?: boolean
  can_update_company?: boolean
  /** DELETE response only: row gone, status "deleted", cascade counts. */
  deleted?: boolean
  deleted_counts?: Record<string, number> | null
}

export interface CompanyCreate {
  name: string
  description: string | null
}

export interface CompanyUpdate {
  name?: string
  description?: string | null
  status?: string
  monthly_budget_usd?: number | null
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

async function fail(response: Response, fallback: string): Promise<never> {
  let detail = ''
  try {
    const error = await response.json()
    detail = typeof error?.detail === 'string' ? error.detail : ''
  } catch {
    /* non-JSON error body */
  }
  throw new Error(detail || fallback)
}

export async function listCompanies(): Promise<CompanyPublic[]> {
  const response = await authFetch(`${API_BASE}/companies`, {
    headers: getHeaders(),
  })
  if (!response.ok) return fail(response, 'Failed to list companies')
  return response.json()
}

export async function createCompany(name: string, description: string): Promise<CompanyPublic> {
  const response = await authFetch(`${API_BASE}/companies`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify({ name, description: description || null }),
  })
  if (!response.ok) return fail(response, 'Failed to create company')
  return response.json()
}

export async function updateCompany(id: string, data: CompanyUpdate): Promise<CompanyPublic> {
  const response = await authFetch(`${API_BASE}/companies/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })
  if (!response.ok) return fail(response, 'Failed to update company')
  return response.json()
}

/**
 * Permanently delete a company and all its data: DELETE
 * /companies/{id}, admin+ of that company. This is a TRUE hard
 * delete (status "deleted", deleted=true, deleted_counts) — it
 * cannot be restored. The UI must confirm first and only show it
 * when can_delete_company / permissions allow.
 */
export async function deleteCompany(id: string): Promise<CompanyPublic> {
  const response = await authFetch(`${API_BASE}/companies/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })
  if (!response.ok) return fail(response, 'Failed to delete company')
  return response.json()
}

/**
 * Archive (reversible soft state): POST /companies/{id}/archive,
 * admin+. Data is kept; restore via PATCH status="active".
 */
export async function archiveCompany(id: string): Promise<CompanyPublic> {
  const response = await authFetch(`${API_BASE}/companies/${encodeURIComponent(id)}/archive`, {
    method: 'POST',
    headers: getHeaders(),
  })
  if (!response.ok) return fail(response, 'Failed to archive company')
  return response.json()
}

/** Restore an archived company (admin+ PATCH status). */
export async function restoreCompany(id: string): Promise<CompanyPublic> {
  return updateCompany(id, { status: 'active' })
}
