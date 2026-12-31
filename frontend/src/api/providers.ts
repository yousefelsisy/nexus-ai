import { authFetch, getAccessToken } from './auth'
export interface ProviderPublic {
  id: string
  name: string
  base_url: string
  status: string
  created_at: string
  updated_at: string
  has_secret: boolean
}

export interface ModelInfo {
  id: string
  display_name: string
  provider_model_id: string
  capabilities: Record<string, unknown>
}

export interface ProviderCreate {
  name: string
  base_url: string
  secret: string
  status?: string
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

export async function listProviders(companyId?: string): Promise<ProviderPublic[]> {
  // With a company, the backend returns only providers that can
  // actually be saved on that company's employees (owned by the
  // company owner); without one, the caller's own providers.
  const query = companyId ? `?company_id=${encodeURIComponent(companyId)}` : ''
  const response = await authFetch(`${API_BASE}/providers${query}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list providers')
  }

  return response.json()
}

export async function createProvider(
  name: string,
  baseUrl: string,
  secret: string
): Promise<ProviderPublic> {
  const response = await authFetch(`${API_BASE}/providers`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify({ name, base_url: baseUrl, secret }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to create provider')
  }

  return response.json()
}

export async function updateProvider(id: string, data: Partial<ProviderCreate>): Promise<ProviderPublic> {
  const response = await authFetch(`${API_BASE}/providers/${id}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to update provider')
  }

  return response.json()
}

export async function deleteProvider(id: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/providers/${id}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to delete provider')
  }
}

export async function probeProvider(id: string): Promise<ModelInfo[]> {
  const response = await authFetch(`${API_BASE}/providers/${id}/probe`, {
    method: 'POST',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to probe provider')
  }

  return response.json()
}