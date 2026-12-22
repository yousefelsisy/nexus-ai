import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { PresenceStrip } from './PresenceStrip'
import * as officeApi from '../api/office'

vi.mock('../api/office', () => ({ getOfficePresence: vi.fn() }))
const mockPresence = vi.mocked(officeApi.getOfficePresence)

afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear() })

describe('PresenceStrip', () => {
  it('pins waiting-on-you first and navigates to approvals', async () => {
    mockPresence.mockResolvedValue({
      unassigned_employees: [],
      employees: [
        { employee_id: 'e1', name: 'سارة', title: 'مديرة', status: 'working', status_text: 'تعمل', current_task: { id: 't1', title: 'خطة الإطلاق', status: 'running' } },
        { employee_id: 'e2', name: 'عمر', title: 'مهندس', status: 'waiting_approval', status_text: 'ينتظر الموافقة', current_task: { id: 't2', title: 'نشر التحديث', status: 'waiting_for_approval' } },
      ],
    })
    const onNavigate = vi.fn()
    render(<PresenceStrip companyId="c1" onNavigate={onNavigate} />)
    const chips = await screen.findAllByTitle(/—/)
    expect(chips[0].getAttribute('title')).toContain('عمر')
    expect(screen.getByText('ينتظر ردك')).toBeTruthy()
    fireEvent.click(chips[0])
    expect(onNavigate).toHaveBeenCalledWith('approvals')
  })

  it('shows empty hint when no employees', async () => {
    mockPresence.mockResolvedValue({ unassigned_employees: [], employees: [] })
    render(<PresenceStrip companyId="c1" onNavigate={vi.fn()} />)
    expect(await screen.findByText(/لا موظفين بعد/)).toBeTruthy()
  })
})
