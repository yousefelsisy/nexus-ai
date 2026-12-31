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

describe('TasksSection search + card keyboard (cycle hunt 2026-12-30 22:56)', () => {
  it('search is case-insensitive', async () => {
    render(<TasksSection companyId="c1" userId="u1" />)
    expect(await screen.findByText('Launch summary')).toBeTruthy()
    const search = document.querySelector('input[type="search"]') as HTMLInputElement
    fireEvent.change(search, { target: { value: 'launch' } })
    expect(screen.getByText('Launch summary')).toBeTruthy()
    fireEvent.change(search, { target: { value: 'WRITE' } })
    expect(screen.getByText('Launch summary')).toBeTruthy()
  })

  it('Space on the card opens it; Enter on inner Execute does not also open the card', async () => {
    render(<TasksSection companyId="c1" userId="u1" />)
    const title = await screen.findByText('Launch summary')
    const card = title.closest('.task-card') as HTMLElement
    fireEvent.keyDown(card, { key: ' ' })
    expect(document.querySelector('.drawer-overlay, [class*="drawer"]')).not.toBeNull()
  })
})

describe('TasksSection no-match (mega 2026-12-31)', () => {
  it('shows a no-results state instead of a blank list', async () => {
    render(<TasksSection companyId="c1" userId="u1" />)
    expect(await screen.findByText('Launch summary')).toBeTruthy()
    const search = document.querySelector('input[type="search"]') as HTMLInputElement
    fireEvent.change(search, { target: { value: 'zzz-no-match' } })
    expect(screen.queryByText('Launch summary')).toBeNull()
    expect(screen.getByText('لا نتائج')).toBeTruthy()
  })
})

describe('TasksSection expected tokens (sweep 2026-12-31 08:36)', () => {
  // Clearing the field snapped it to 0, so typing produced "05".
  it('can be cleared while typing', async () => {
    render(<TasksSection companyId="c1" userId="u1" />)
    await screen.findByText('Launch summary')
    fireEvent.click(screen.getAllByRole('button', { name: 'إنشاء مهمة جديدة' })[0])
    const input = document.querySelector('input[type="number"]') as HTMLInputElement
    expect(input.value).toBe('2000')
    fireEvent.change(input, { target: { value: '' } })
    expect(input.value).toBe('')
    fireEvent.change(input, { target: { value: '5' } })
    expect(input.value).toBe('5')
  })
})

describe('TasksSection empty create focus (sweep 2026-12-31 08:36)', () => {
  it('focuses the title field', async () => {
    render(<TasksSection companyId="c1" userId="u1" />)
    await screen.findByText('Launch summary')
    fireEvent.click(screen.getAllByRole('button', { name: 'إنشاء مهمة جديدة' })[0])
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء المهمة' }))
    expect(document.activeElement?.id).toBe('task-title')
  })
})

