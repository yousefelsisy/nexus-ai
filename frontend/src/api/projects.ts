import { authFetch, getAccessToken } from './auth'
const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export type ProjectStatus = 'active' | 'unfinished' | 'completed' | 'archived'

export interface ProjectPublic {
  id: string
  name: string
  description: string | null
  status: ProjectStatus
  folder_path: string
  company_id: string | null
  created_at: string
  updated_at: string
  completed_at?: string | null
}

export interface ProjectInput {
  name: string
  description?: string | null
  status?: ProjectStatus
  folder_path?: string | null
  company_id?: string | null
}

function headers(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${API_BASE}${path}`, { ...init, headers: headers() })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error.detail || 'Request failed')
  }
  return response.json()
}

export function listProjects(status?: string, companyId?: string | null): Promise<ProjectPublic[]> {
  const params = new URLSearchParams()
  if (status) params.set('status', status)
  if (companyId) params.set('company_id', companyId)
  const query = params.toString()
  return request(`/projects${query ? `?${query}` : ''}`)
}

export function createProject(data: ProjectInput): Promise<ProjectPublic> {
  return request('/projects', { method: 'POST', body: JSON.stringify(data) })
}

export function updateProject(id: string, data: Partial<ProjectInput>): Promise<ProjectPublic> {
  return request(`/projects/${id}`, { method: 'PATCH', body: JSON.stringify(data) })
}

export function deleteProject(id: string): Promise<ProjectPublic> {
  return request(`/projects/${id}`, { method: 'DELETE' })
}
