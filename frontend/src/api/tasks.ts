import { authFetch, getAccessToken } from './auth'
export interface TaskPublic {
  id: string
  company_id: string
  employee_id: string
  title: string
  prompt: string
  status: string
  result_text: string | null
  error: string | null
  prompt_tokens: number | null
  completion_tokens: number | null
  cost_usd: number | null
  cost_estimated: boolean
  requires_approval: boolean
  priority: number
  retry_count: number
  dead_letter: boolean
  created_at: string
  updated_at: string
  started_at: string | null
  finished_at: string | null
}

export interface TaskCreate {
  title: string
  prompt: string
  employee_id: string
  requires_approval?: boolean
}

export type TaskStatus = 'queued' | 'running' | 'completed' | 'failed'

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
  }
}

export async function listTasks(companyId: string): Promise<TaskPublic[]> {
  const response = await authFetch(`${API_BASE}/tasks?company_id=${companyId}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list tasks')
  }

  return response.json()
}

export async function createTask(
  companyId: string,
  title: string,
  prompt: string,
  employeeId: string,
  requiresApproval = false
): Promise<TaskPublic> {
  const response = await authFetch(`${API_BASE}/tasks?company_id=${companyId}`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify({ title, prompt, employee_id: employeeId, requires_approval: requiresApproval }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to create task')
  }

  return response.json()
}

export async function runTask(companyId: string, taskId: string): Promise<TaskPublic> {
  const response = await authFetch(`${API_BASE}/tasks/${taskId}/run?company_id=${companyId}`, {
    method: 'POST',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to run task')
  }

  return response.json()
}

export async function updateTask(
  companyId: string,
  id: string,
  data: Partial<Omit<TaskCreate, 'employee_id'>>
): Promise<TaskPublic> {
  const response = await authFetch(`${API_BASE}/tasks/${id}?company_id=${companyId}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to update task')
  }

  return response.json()
}

export async function deleteTask(companyId: string, id: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/tasks/${id}?company_id=${companyId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to delete task')
  }
}