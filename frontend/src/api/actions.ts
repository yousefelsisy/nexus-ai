import { apiFetch } from './auth'
import { t } from '../i18n'

export interface AgentActionPayload {
  employee_id: string
  action: 'create_department' | 'hire_employee' | 'fire_employee' | 'edit_office' | 'create_task'
  payload: Record<string, unknown>
}

export interface AgentActionResult {
  success: boolean
  proposal_id: string | null
  action: string
  message: string
}

export interface ProposalDecision {
  decision: 'approve' | 'reject' | 'forward'
  note?: string
  action_payload?: Record<string, unknown>
}

export interface ProposalPublic {
  id: string
  company_id: string
  from_employee_id: string | null
  current_reviewer_employee_id: string | null
  action: string
  payload: string
  status: string
  history: string
  result: string | null
  executed_at: string | null
  created_at: string
  updated_at: string
}

export async function executeAgentAction(companyId: string, data: AgentActionPayload): Promise<AgentActionResult> {
  const response = await apiFetch(`/actions?company_id=${companyId}`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تنفيذ الإجراء"))
  }
  return response.json()
}

export async function listProposals(companyId: string, status?: string): Promise<ProposalPublic[]> {
  const url = status
    ? `/actions/proposals?company_id=${companyId}&status=${status}`
    : `/actions/proposals?company_id=${companyId}`
  const response = await apiFetch(url)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل المقترحات"))
  }
  return response.json()
}

export async function decideProposal(companyId: string, proposalId: string, decision: ProposalDecision): Promise<ProposalPublic> {
  const response = await apiFetch(`/actions/proposals/${proposalId}/decide?company_id=${companyId}`, {
    method: 'POST',
    body: JSON.stringify(decision),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل اتخاذ القرار"))
  }
  return response.json()
}