import { apiFetch } from './auth'
import { t } from '../i18n'

export interface DepartmentCreate {
  name: string
  description?: string
  color?: string
  head_employee_id?: string
}

export interface DepartmentUpdate {
  name?: string
  description?: string
  color?: string
  head_employee_id?: string
}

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
  id: string
  name: string
  role: string
  rank: string
  department_id: string | null
  department_name: string | null
  department_color: string | null
  is_department_head: boolean
  children: OrgChartNode[]
}

export interface OrgChartResponse {
  company_id: string
  company_name: string
  departments: DepartmentPublic[]
  tree: OrgChartNode[]
}

export async function listDepartments(companyId: string): Promise<DepartmentPublic[]> {
  const response = await apiFetch(`/org/departments?company_id=${companyId}`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل الأقسام"))
  }
  return response.json()
}

export async function createDepartment(companyId: string, data: DepartmentCreate): Promise<DepartmentPublic> {
  const response = await apiFetch(`/org/departments?company_id=${companyId}`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إنشاء القسم"))
  }
  return response.json()
}

export async function getDepartment(companyId: string, departmentId: string): Promise<DepartmentPublic> {
  const response = await apiFetch(`/org/departments/${departmentId}?company_id=${companyId}`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل القسم"))
  }
  return response.json()
}

export async function updateDepartment(companyId: string, departmentId: string, data: DepartmentUpdate): Promise<DepartmentPublic> {
  const response = await apiFetch(`/org/departments/${departmentId}?company_id=${companyId}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحديث القسم"))
  }
  return response.json()
}

export async function deleteDepartment(companyId: string, departmentId: string): Promise<void> {
  const response = await apiFetch(`/org/departments/${departmentId}?company_id=${companyId}`, {
    method: 'DELETE',
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل حذف القسم"))
  }
}

export async function getOrgChart(companyId: string): Promise<OrgChartResponse> {
  const response = await apiFetch(`/org/companies/${companyId}/org-chart`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل المخطط التنظيمي"))
  }
  return response.json()
}

// Keys only: translate at call time. Evaluating t() at module load
// froze Arabic labels before initI18n() loaded the dictionary
// (CommandPalette imports this module statically).
const RANK_LABELS: Record<string, string> = {
  ceo: "الرئيس التنفيذي",
  department_head: "رئيس قسم",
  team_lead: "قائد فريق",
  senior: "كبير",
  member: "عضو",
  intern: "متدرب",
}

const RANK_COLORS: Record<string, string> = {
  ceo: '#7c3aed',
  department_head: '#0e7490',
  team_lead: '#146c43',
  senior: '#96600a',
  member: '#64748b',
  intern: '#9ca3af',
}

export function getRankLabel(rank: string): string {
  return RANK_LABELS[rank] ? t(RANK_LABELS[rank]) : rank
}

export function getRankColor(rank: string): string {
  return RANK_COLORS[rank] || '#64748b'
}