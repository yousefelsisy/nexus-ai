import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { BoardsSection } from './BoardsSection'
import { createBoardCard } from '../api/boards'

vi.mock('../api/boards', () => ({
  getTaskBoard: vi.fn().mockResolvedValue({
    columns: [
      { column: 'planned', title: 'Planned', cards: [{
        id: 'm1', company_id: 'c1', board: 'tasks', column: 'planned',
        title: 'Manual card', body: '', task_id: null, memory_id: null,
        employee_id: null, position: 0, created_by_user_id: 'u1',
        created_at: '', updated_at: '',
      }] },
      {
        column: 'done', title: 'Done',
        cards: [{
          id: 'task_t1', company_id: 'c1', board: 'tasks', column: 'done',
          title: 'Real task', body: '', task_id: 't1', memory_id: null,
          employee_id: null, position: 0, created_by_user_id: '',
          created_at: '', updated_at: '',
        }],
      },
      { column: 'running', title: 'Running', cards: [] },
    ],
  }),
  createBoardCard: vi.fn(),
  updateBoardCard: vi.fn(),
  deleteBoardCard: vi.fn(),
  getMemoryBoard: vi.fn().mockResolvedValue([]),
  getColumnOrder: () => ['planned', 'running', 'done'],
  getColumnTitle: (c: string) => c,
}))
vi.mock('../api/hiring', () => ({
  listHiringRequests: vi.fn().mockResolvedValue([]),
  createHiringRequest: vi.fn(), proposeHiringRequest: vi.fn(),
  approveHiringRequest: vi.fn(), rejectHiringRequest: vi.fn(),
}))
vi.mock('../api/actions', () => ({
  listProposals: vi.fn().mockResolvedValue([]),
  decideProposal: vi.fn(),
}))
vi.mock('../api/employees', () => ({
  listEmployees: vi.fn().mockResolvedValue([]),
}))

afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('BoardsSection task board', () => {
  // Sweep 2026-12-28: move buttons on task-generated cards PATCHed
  // /boards/<company>/cards/task_<id> and 404'd; the backend only
  // allows moving manual cards.
  it('offers move buttons only on manual cards', async () => {
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Manual card')).toBeTruthy()
    expect(screen.getByText('Real task')).toBeTruthy()
    // Manual card (planned) can move to running/done; the real task
    // card (done) must not offer moves to planned/running.
    expect(screen.getByRole('button', { name: '→ running' })).toBeTruthy()
    expect(screen.getByRole('button', { name: '→ done' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: '→ planned' })).toBeNull()
  })

  // Sweep 2026-12-29 09:54: the column count badge set a dark
  // background with no text colour, so the number was unreadable.
  it('column count badge uses light text on its dark background', async () => {
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Manual card')).toBeTruthy()
    const badges = [...document.querySelectorAll('.status-badge')]
      .filter(el => /^\d+$/.test(el.textContent?.trim() ?? ''))
    expect(badges.length).toBeGreaterThan(0)
    for (const badge of badges) {
      expect((badge as HTMLElement).style.color).toBe('rgb(255, 255, 255)')
    }
  })

  // Sweep 2026-12-28 20:54: double-clicking Add in the add-card
  // modal created two identical cards (modal stays open until the
  // request lands and the button was never disabled).
  it('double-clicking Add creates only one card', async () => {
    let resolveCreate: (v: unknown) => void = () => {}
    vi.mocked(createBoardCard).mockImplementation(
      () => new Promise(res => { resolveCreate = res }) as never,
    )
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Manual card')).toBeTruthy()
    fireEvent.click(screen.getAllByRole('button', { name: /\+ (Card|بطاقة)/ })[0])
    const title = await screen.findByLabelText(/title|العنوان/i)
    fireEvent.change(title, { target: { value: 'Twin check' } })
    const add = screen.getByRole('button', { name: /^(Add|إضافة)$/ })
    fireEvent.click(add)
    fireEvent.click(add)
    expect(createBoardCard).toHaveBeenCalledTimes(1)
    expect((add as HTMLButtonElement).disabled).toBe(true)
    resolveCreate({
      id: 'm2', company_id: 'c1', board: 'tasks', column: 'planned',
      title: 'Twin check', body: '', task_id: null, memory_id: null,
      employee_id: null, position: 1, created_by_user_id: 'u1',
      created_at: '', updated_at: '',
    })
    expect(await screen.findByText('Twin check')).toBeTruthy()
  })
})
