import { authFetch, getAccessToken } from './auth'
export interface BudgetInfo {
  company_id: string
  monthly_budget_usd: number | null
  current_month_costs_usd: number
  total_costs_usd: number
  budget_percent_used: number
}

export interface EmployeeBudgetInfo {
  employee_id: string
  per_task_cap_usd: number | null
  current_task_cost_usd: number
  total_costs_usd: number
}

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

export async function getCompanyBudget(companyId: string): Promise<BudgetInfo> {
  const r = await authFetch(`${API_BASE}/budgets?company_id=${companyId}`, { headers: getHeaders() })
  if (!r.ok) throw new Error('Failed to get budget')
  return r.json()
}

export async function updateCompanyBudget(companyId: string, monthlyBudgetUsd: number): Promise<BudgetInfo> {
  const r = await authFetch(`${API_BASE}/budgets?company_id=${companyId}`, {
    method: 'PATCH', headers: getHeaders(),
    body: JSON.stringify({ monthly_budget_usd: monthlyBudgetUsd }),
  })
  if (!r.ok) throw new Error('Failed to update budget')
  return r.json()
}

export async function updateEmployeeCap(companyId: string, employeeId: string, cap: number): Promise<EmployeeBudgetInfo> {
  const r = await authFetch(`${API_BASE}/budgets/employees/${employeeId}?company_id=${companyId}`, {
    method: 'PATCH', headers: getHeaders(),
    body: JSON.stringify({ per_task_cap_usd: cap }),
  })
  if (!r.ok) throw new Error('Failed to update employee cap')
  return r.json()
}
