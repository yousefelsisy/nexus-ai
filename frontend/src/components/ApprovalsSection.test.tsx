import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { ApprovalsSection } from './ApprovalsSection'
import * as approvalsApi from '../api/approvals'
import * as tasksApi from '../api/tasks'

vi.mock('../api/tasks', () => ({
  listTasks: vi.fn().mockResolvedValue([{ id: 't1', title: 'Quarterly report' }]),
}))

vi.mock('../api/approvals', () => ({
  listApprovals: vi.fn(),
  approveRequest: vi.fn().mockResolvedValue({}),
  rejectRequest: vi.fn().mockResolvedValue({}),
}))

const mockList = vi.mocked(approvalsApi.listApprovals)
const mockApprove = vi.mocked(approvalsApi.approveRequest)
const mockTasks = vi.mocked(tasksApi.listTasks)

afterEach(() => { cleanup(); vi.clearAllMocks() })

const pending = [{
  id: 'a1', company_id: 'c1', task_id: 't1', approval_type: 'manual',
  status: 'pending', reason: 'Needs a decision', requested_at: '', reviewed_at: null,
}]

describe('ApprovalsSection keyboard', () => {
  it('A approves when not typing, but never behind an open modal', async () => {
    mockList.mockResolvedValue(pending)
    render(<ApprovalsSection companyId="c1" />)
    expect(await screen.findByText('Needs a decision')).toBeTruthy()

    const overlay = document.createElement('div')
    overlay.className = 'modal-overlay'
    document.body.appendChild(overlay)
    fireEvent.keyDown(window, { key: 'a' })
    expect(mockApprove).not.toHaveBeenCalled()
    overlay.remove()

    fireEvent.keyDown(window, { key: 'a' })
    expect(mockApprove).toHaveBeenCalledWith('c1', 'a1')
  })

  it('shows which task is waiting for the decision', async () => {
    mockList.mockResolvedValue(pending)
    render(<ApprovalsSection companyId="c1" />)
    expect(await screen.findByText(/Quarterly report/)).toBeTruthy()
    expect(mockTasks).toHaveBeenCalledWith('c1')
  })

  it('clears the previous company requests on switch', async () => {
    mockList.mockResolvedValueOnce(pending)
    const view = render(<ApprovalsSection companyId="c1" />)
    expect(await screen.findByText('Needs a decision')).toBeTruthy()
    mockList.mockResolvedValueOnce([])
    view.rerender(<ApprovalsSection companyId="c2" />)
    expect(screen.queryByText('Needs a decision')).toBeNull()
    expect(await screen.findByText(/لا توجد طلبات موافقة/)).toBeTruthy()
  })
})

describe('ApprovalsSection focus after decision (cycle 2026-12-30 23:33)', () => {
  it('lands focus on the heading when the last request is decided', async () => {
    mockList.mockResolvedValueOnce(pending)
    render(<ApprovalsSection companyId="c1" />)
    const approve = await screen.findByRole('button', { name: 'موافقة وتشغيل' })
    mockList.mockResolvedValueOnce([])
    approve.focus()
    fireEvent.click(approve)
    await screen.findByText(/لا توجد طلبات موافقة/)
    // requestAnimationFrame in act()
    await new Promise(r => requestAnimationFrame(r))
    expect(document.activeElement).not.toBe(document.body)
    expect(document.activeElement?.tagName).toBe('H2')
  })
})
