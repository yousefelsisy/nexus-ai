import { render, screen, cleanup } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DashboardSection } from './DashboardSection'

const mockFetch = vi.fn()
globalThis.fetch = mockFetch

const now = new Date().toISOString()
function routeFetch() {
  mockFetch.mockImplementation(async (url: string) => {
    const body = url.includes('/employees')
      ? [{ id: 'e1', name: 'Atlas', role: 'Analyst', rank: 'ceo', department_id: 'd1' }]
      : url.includes('/departments')
        ? [{ id: 'd1', name: 'Marketing' }]
        : url.includes('/projects')
          ? [{ id: 'p1', name: 'Q1 launch site', description: 'Marketing', status: 'active', folder_path: '/tmp/p1', company_id: 'c1', created_at: now, updated_at: now }]
          : url.includes('/tasks')
            ? [{ id: 't1', company_id: 'c1', employee_id: 'e1', title: 'Pricing scan', prompt: '', status: 'completed', created_at: now, updated_at: now, started_at: now, finished_at: now }]
            : url.includes('/office') || url.includes('presence')
              ? { employees: [{ employee_id: 'e1', name: 'Atlas', title: 'Analyst', status: 'working', status_text: '', current_task: null }], summary: { pending_approvals: 0, working: 1 } }
              : url.includes('/admin')
                ? { count: 0, items: [] }
                : url.includes('/budget')
                  ? { current_month_costs_usd: 1.5 }
                  : []
    return { ok: true, json: async () => body }
  })
}

beforeEach(() => { mockFetch.mockReset(); localStorage.clear() })
afterEach(() => cleanup())

describe('DashboardSection overview redesign', () => {
  it('renders stat cards, active projects, activity, recent runs and today from real data', async () => {
    routeFetch()
    render(<DashboardSection companyId="c1" onNavigate={vi.fn()} />)
    expect(await screen.findByText('موظفون نشطون')).toBeInTheDocument()
    expect(screen.getByText('مشاريع جارية')).toBeInTheDocument()
    expect(screen.getByText('مهام اكتملت اليوم')).toBeInTheDocument()
    expect(screen.getAllByText('Q1 launch site').length).toBeGreaterThan(0)
    expect(screen.getByText('المشاريع النشطة')).toBeInTheDocument()
    expect(screen.getByText('أحدث التشغيلات')).toBeInTheDocument()
    expect(screen.getAllByText('Pricing scan').length).toBeGreaterThan(0)
    expect(screen.getByText('تشغيلات اليوم')).toBeInTheDocument()
    expect(screen.getByText('فتح لوحة المهام')).toBeInTheDocument()
  })
})
