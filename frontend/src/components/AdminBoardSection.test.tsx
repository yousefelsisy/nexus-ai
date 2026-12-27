import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import { AdminBoardSection } from './AdminBoardSection'
import { adminBoard } from '../api/skills'

vi.mock('../api/skills', () => ({
  adminBoard: vi.fn(),
  adminAction: vi.fn(),
}))

describe('AdminBoardSection layout', () => {
  afterEach(() => cleanup())

  it('uses header + summary chips + card grid instead of crammed inline styles', async () => {
    vi.mocked(adminBoard).mockResolvedValue({
      count: 2,
      items: [
        {
          id: '1', company_id: 'c1', kind: 'approval', title: 'Approve budget',
          detail: 'Details', from: 'CEO', company: 'Acme', actions: ['approve', 'reject'],
        },
        {
          id: '2', company_id: 'c1', kind: 'task_blocked', title: 'Blocked task',
          detail: 'Waiting', actions: ['reply'],
        },
      ],
    } as never)
    const { container } = render(<AdminBoardSection companyId="c1" />)
    await screen.findByText('Approve budget')
    expect(container.querySelector('.admin-board-header')).not.toBeNull()
    expect(container.querySelectorAll('.admin-board-summary-chip')).toHaveLength(2)
    expect(container.querySelectorAll('.admin-board-grid .admin-board-card')).toHaveLength(2)
    // No inline-style cramming left on the cards.
    expect((container.querySelector('.admin-board-card') as HTMLElement).style.padding).toBe('')
    expect(screen.getAllByLabelText('رد/ملحوظة', { selector: 'textarea' })).toHaveLength(2)
  })

  it('empty state fills the space', async () => {
    vi.mocked(adminBoard).mockResolvedValue({ count: 0, items: [] } as never)
    const { container } = render(<AdminBoardSection companyId="c1" />)
    await screen.findByText(/لا شيء يحتاج ردك/)
    expect(container.querySelector('.admin-board-empty')).not.toBeNull()
  })
})
