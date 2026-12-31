import { authFetch, getAccessToken } from './auth'
import { t } from '../i18n'
export interface DepartmentPublic {
  id: string
  company_id: string
  name: string
  description: string | null
  color: string | null
  head_employee_id: string | null
  created_at: string
  updated_at: string
}

export interface OrgChartNode {
  employee: EmployeePublic
  department: DepartmentPublic | null
  children: OrgChartNode[]
}

export interface EmployeePublic {
  id: string
  company_id: string
  name: string
  role: string
  system_prompt: string | null
  provider_connection_id: string | null
  provider_model_id: string | null
  status: string
  department_id: string | null
  rank: string
  manager_id: string | null
  memory_scopes: string[]
  task_scope: string
  assigner_id: string | null
  can_edit_office: boolean
  can_hire: boolean
  can_create_department: boolean
  can_fire: boolean
  can_manage_tasks: boolean
  can_manage_memory: boolean
  created_at: string
  updated_at: string
}

export interface EmployeeCreate {
  name: string
  role: string
  system_prompt: string | null
  provider_connection_id: string | null
  provider_model_id: string | null
  department_id: string | null
  rank: string
  manager_id: string | null
  memory_scopes: string[]
  task_scope: string
  assigner_id: string | null
  can_edit_office: boolean
  can_hire: boolean
  can_create_department: boolean
  can_fire: boolean
  can_manage_tasks: boolean
  can_manage_memory: boolean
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

export async function listEmployees(companyId: string): Promise<EmployeePublic[]> {
  const response = await authFetch(`${API_BASE}/employees?company_id=${companyId}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list employees')
  }

  return response.json()
}

export async function createEmployee(
  companyId: string,
  data: EmployeeCreate
): Promise<EmployeePublic> {
  const response = await authFetch(`${API_BASE}/employees?company_id=${companyId}`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to create employee')
  }

  return response.json()
}

export async function updateEmployee(
  companyId: string,
  id: string,
  data: Partial<EmployeeCreate>
): Promise<EmployeePublic> {
  const response = await authFetch(`${API_BASE}/employees/${id}?company_id=${companyId}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to update employee')
  }

  return response.json()
}

export async function deleteEmployee(companyId: string, id: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/employees/${id}?company_id=${companyId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to delete employee')
  }
}

export async function listDepartments(companyId: string): Promise<DepartmentPublic[]> {
  const response = await authFetch(`${API_BASE}/org/departments?company_id=${companyId}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list departments')
  }

  return response.json()
}

export async function getOrgChart(companyId: string): Promise<OrgChartNode[]> {
  const response = await authFetch(`${API_BASE}/org/companies/${companyId}/org-chart`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to get org chart')
  }

  return response.json()
}

export const EMPLOYEE_RANKS = [
  { value: 'ceo', label: "المدير التنفيذي" },
  { value: 'department_head', label: "رئيس قسم" },
  { value: 'team_lead', label: "قائد فريق" },
  { value: 'senior', label: "أقدم" },
  { value: 'member', label: "عضو" },
  { value: 'intern', label: "متدرب" },
] as const

export const TASK_SCOPES = [
  { value: 'own', label: "مهامي فقط" },
  { value: 'department', label: "مهام القسم" },
  { value: 'company', label: "مهام الشركة" },
] as const

export const MEMORY_SCOPES = [
  { value: 'company', label: "شركة" },
  { value: 'employee', label: "موظف" },
  { value: 'task', label: "مهمة" },
  { value: 'user', label: "مستخدم" },
] as const

export const ACTION_PERMISSIONS = [
  { key: 'can_edit_office', label: "تعديل المكتب" },
  { key: 'can_hire', label: "توظيف" },
  { key: 'can_create_department', label: "إنشاء قسم" },
  { key: 'can_fire', label: "فصل" },
  { key: 'can_manage_tasks', label: "إدارة مهام" },
  { key: 'can_manage_memory', label: "إدارة ذاكرة" },
] as const