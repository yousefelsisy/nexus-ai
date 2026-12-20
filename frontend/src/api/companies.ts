export interface CompanyPublic {
  id: string
  name: string
  description: string | null
  status: string
  created_at: string
  updated_at: string
}

export interface CompanyCreate {
  name: string
  description: string | null
}

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000'

function getHeaders(): Record<string, string> {
  const token = localStorage.getItem('access_token')
  return {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
  }
}

export async function listCompanies(): Promise<CompanyPublic[]> {
  const response = await fetch(`${API_BASE}/companies`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list companies')
  }

  return response.json()
}

export async function createCompany(name: string, description: string): Promise<CompanyPublic> {
  const response = await fetch(`${API_BASE}/companies`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify({ name, description: description || null }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to create company')
  }

  return response.json()
}

export async function updateCompany(id: string, data: Partial<CompanyCreate>): Promise<CompanyPublic> {
  const response = await fetch(`${API_BASE}/companies/${id}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to update company')
  }

  return response.json()
}

export async function archiveCompany(id: string): Promise<CompanyPublic> {
  const response = await fetch(`${API_BASE}/companies/${id}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to archive company')
  }

  return response.json()
}