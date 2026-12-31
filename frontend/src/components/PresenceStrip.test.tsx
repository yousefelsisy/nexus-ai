import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { PresenceStrip } from './PresenceStrip'
import * as uxApi from '../api/ux'

vi.mock('../api/ux', () => ({ getWorkStatus: vi.fn(), getSyncStatus: () => 'polling', SYNC_EVENT: 'nexus-sync', SYNC_STATUS_EVENT: 'nexus-sync-status' }))
const mockPresence = vi.mocked(uxApi.getWorkStatus)

afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear() })

describe('PresenceStrip', () => {
  it('pins waiting-on-you first and navigates to approvals', async () => {
    mockPresence.mockResolvedValue({
      company_id: 'c1', generated_at: '', active_tasks: [], pending_approvals: [],
      live: { poll_url: '', events_url: '', recommended_poll_seconds: 5 },
      summary: { employees_total: 2, employees_active: 2, working: 1, waiting_approval: 1, waiting_input: 0, blocked: 0, idle: 0, tasks_by_status: {}, active_tasks: 2, pending_approvals: 1, unread_notifications: 3 },
      employees: [
        { employee_id: 'e1', name: 'سارة', title: 'مديرة', status: 'working', status_text: 'تعمل', current_task: { id: 't1', title: 'خطة الإطلاق', status: 'running' } },
        { employee_id: 'e2', name: 'عمر', title: 'مهندس', status: 'waiting_approval', status_text: 'ينتظر الموافقة', current_task: { id: 't2', title: 'نشر التحديث', status: 'waiting_for_approval' } },
      ],
    })
    const onNavigate = vi.fn()
    render(<PresenceStrip companyId="c1" onNavigate={onNavigate} />)
    // Compact presence bar by default; expand to see people chips.
    expect(await screen.findByText('الحضور')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('إظهار شريط الحضور'))
    const chips = await screen.findAllByTitle(/—/)
    expect(chips[0].getAttribute('title')).toContain('عمر')
    expect(screen.getAllByText(/ينتظر ردك/)[0]).toBeTruthy()
    expect(screen.getByText(/مهام جارية/)).toBeTruthy()
    expect(screen.getByText(/إشعارات غير مقروءة/)).toBeTruthy()
    fireEvent.click(chips[0])
    expect(onNavigate).toHaveBeenCalledWith('approvals')
  })

  it('shows empty hint when no employees', async () => {
    mockPresence.mockResolvedValue({
      company_id: 'c1', generated_at: '', active_tasks: [], pending_approvals: [], employees: [],
      live: { poll_url: '', events_url: '', recommended_poll_seconds: 5 },
      summary: { employees_total: 0, employees_active: 0, working: 0, waiting_approval: 0, waiting_input: 0, blocked: 0, idle: 0, tasks_by_status: {}, active_tasks: 0, pending_approvals: 0, unread_notifications: 0 },
    })
    render(<PresenceStrip companyId="c1" onNavigate={vi.fn()} />)
    expect(await screen.findByText(/لا موظفين بعد/)).toBeTruthy()
  })
})

describe('PresenceStrip refresh', () => {
  it('re-polls even while sync is live so a first employee appears', async () => {
    const { act } = await import('@testing-library/react')
    vi.useFakeTimers()
    try {
      const base = {
        company_id: 'c1', generated_at: '', active_tasks: [], pending_approvals: [],
        live: { poll_url: '', events_url: '', recommended_poll_seconds: 5 },
        summary: { employees_total: 0, employees_active: 0, working: 0, waiting_approval: 0, waiting_input: 0, blocked: 0, idle: 0, tasks_by_status: {}, active_tasks: 0, pending_approvals: 0, unread_notifications: 0 },
        employees: [] as never[],
      }
      mockPresence
        .mockResolvedValueOnce(base)
        .mockResolvedValue({
          ...base,
          summary: { ...base.summary, employees_total: 1, employees_active: 1, idle: 1 },
          employees: [
            { employee_id: 'e1', name: 'Alice', title: 'CEO', status: 'idle', status_text: 'Available', current_task: null },
          ] as never[],
        })
      render(<PresenceStrip companyId="c1" onNavigate={vi.fn()} />)
      await act(async () => { await Promise.resolve() })
      expect(screen.getByText(/لا موظفين بعد/)).toBeTruthy()
      // 5s poll even while sync is live (sweep 2026-12-29 14:54:
      // 15s left "no employees yet" up after creating one).
      await act(async () => { vi.advanceTimersByTime(5000) })
      await act(async () => { await Promise.resolve() })
      expect(mockPresence.mock.calls.length).toBeGreaterThan(1)
      expect(screen.queryByText(/لا موظفين بعد/)).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('PresenceStrip avatar initials (sweep 2026-12-31 07:54)', () => {
  it('emoji-first and Arabic names get readable two-letter initials', async () => {
    mockPresence.mockResolvedValue({
      company_id: 'c1', generated_at: '', active_tasks: [], pending_approvals: [],
      live: { poll_url: '', events_url: '', recommended_poll_seconds: 5 },
      summary: { employees_total: 2, employees_active: 2, working: 0, waiting_approval: 0, waiting_input: 0, blocked: 0, idle: 2, tasks_by_status: {}, active_tasks: 0, pending_approvals: 0, unread_notifications: 0 },
      employees: [
        { employee_id: 'e1', name: '🚀 Rocket Person', title: 'Analyst', status: 'idle', status_text: 'Available', current_task: null },
        { employee_id: 'e2', name: 'أحمد محمد السيد', title: 'Manager', status: 'idle', status_text: 'Available', current_task: null },
      ],
    } as never)
    const { container } = render(<PresenceStrip companyId="c1" onNavigate={vi.fn()} />)
    expect(await screen.findByText('الحضور')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('إظهار شريط الحضور'))
    await screen.findByText('🚀 Rocket Person')
    const avatars = [...container.querySelectorAll('.presence-avatar')].map(e => e.textContent)
    expect(avatars).toContain('RP')
    expect(avatars).toContain('أ\u200Cم')
  })
})
