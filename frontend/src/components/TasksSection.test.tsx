import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { TasksSection } from './TasksSection'

vi.mock('../api/tasks', () => ({
  listTasks: vi.fn().mockResolvedValue([{
    id: 't1', company_id: 'c1', employee_id: 'e1', title: 'Launch summary',
    prompt: 'Write it', status: 'queued', result: null, error: null,
    created_at: '2026-12-28T08:00:00Z', updated_at: '2026-12-28T08:00:00Z',
  }]),
  createTask: vi.fn(),
  runTask: vi.fn(),
}))
vi.mock('../api/employees', () => ({
  listEmployees: vi.fn().mockResolvedValue([{
    id: 'e1', name: 'Maya Chen', role: 'CEO', status: 'active',
  }]),
}))
vi.mock('../api/ux', () => ({
  FOCUS_EVENT: 'nexus-focus',
  planPreview: vi.fn().mockResolvedValue({
    company_id: 'c1', title: 'Launch summary', goal: 'Write it',
    creates_nothing: true, executed: false, steps: [],
    totals: {
      steps: 1, prompt_tokens: 8, completion_tokens: 2000, total_tokens: 2008,
      estimated_cost_usd: null, known_cost_subtotal_usd: 0,
      pricing_complete: false, is_estimate: true,
    },
    budget: {
      monthly_budget_usd: null, current_month_costs_usd: 0, total_costs_usd: 0,
      remaining_monthly_budget_usd: null, budget_percent_used: null, note: '',
      projected_remaining_monthly_budget_usd: null, within_company_budget: null,
    },
    approval_required: false, approval_reasons: [], can_run: true, blockers: [],
    provider_quota: { status: 'unknown', remaining_tokens: null, remaining_requests: null, note: '' },
  }),
}))

afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear() })

describe('TasksSection plan preview', () => {
  // Sweep 2026-12-28: Esc did nothing on this dialog, unlike every
  // other modal in the app.
  it('closes with Escape', async () => {
    render(<TasksSection companyId="c1" userId="u1" />)
    const execute = await screen.findByRole('button', { name: 'تنفيذ' })
    fireEvent.click(execute)
    expect(await screen.findByRole('dialog')).toBeTruthy()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
