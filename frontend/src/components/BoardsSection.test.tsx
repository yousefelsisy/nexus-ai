import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { BoardsSection } from './BoardsSection'
import { createBoardCard, updateBoardCard } from '../api/boards'

vi.mock('../api/boards', () => ({
  getTaskBoard: vi.fn().mockResolvedValue({
    columns: [
      { column: 'planned', title: 'Planned', cards: [{
        id: 'm1', company_id: 'c1', board: 'tasks', column: 'planned',
        title: 'Manual card', body: '', task_id: null, memory_id: null,
        employee_id: null, position: 0, created_by_user_id: 'u1',
        created_at: '', updated_at: '',
      }, {
        // Manual card that merely LINKS a task (real id, task_id set)
        id: 'm-linked', company_id: 'c1', board: 'tasks', column: 'planned',
        title: 'Linked manual card', body: 'note', task_id: 't9', memory_id: null,
        employee_id: null, position: 1, created_by_user_id: 'u1',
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
    // Both planned manual cards (plain + task-linked) offer moves;
    // the synthetic task card offers none.
    expect(screen.getAllByRole('button', { name: '→ running' })).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: '→ done' })).toHaveLength(2)
    expect(screen.queryByRole('button', { name: '→ planned' })).toBeNull()
  })

  // Sweep 2026-12-30 00:54: a manual card linked to a task had no
  // Edit/Delete/move in the UI (buttons keyed on task_id), even
  // though the backend allows editing/deleting it.
  it('linked manual card can be edited and deleted from the UI', async () => {
    vi.mocked(updateBoardCard).mockResolvedValue({
      id: 'm-linked', company_id: 'c1', board: 'tasks', column: 'planned',
      title: 'Linked card renamed', body: 'note2', task_id: 't9', memory_id: null,
      employee_id: null, position: 1, created_by_user_id: 'u1',
      created_at: '', updated_at: '',
    } as never)
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Linked manual card')).toBeTruthy()
    // Edit + Delete exist for the two manual cards, not the task card
    expect(screen.getAllByRole('button', { name: /^(Edit|تعديل)$/ })).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: /^(Delete|حذف)$/ })).toHaveLength(2)
    fireEvent.click(screen.getAllByRole('button', { name: /^(Edit|تعديل)$/ })[1])
    const title = await screen.findByDisplayValue('Linked manual card')
    fireEvent.change(title, { target: { value: 'Linked card renamed' } })
    fireEvent.click(screen.getByRole('button', { name: /^(Save|حفظ)$/ }))
    expect(await screen.findByText('Linked card renamed')).toBeTruthy()
    expect(updateBoardCard).toHaveBeenCalledWith('c1', 'm-linked',
      expect.objectContaining({ title: 'Linked card renamed' }))
  })

  // Sweep 2026-12-30 01:54: a manual card's footer buttons (two
  // moves + Edit + Delete) spilled past the card border in a narrow
  // column because neither flex row could wrap.
  it('card footer buttons can wrap inside the card', async () => {
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Manual card')).toBeTruthy()
    const del = screen.getAllByRole('button', { name: /^(Delete|حذف)$/ })[0]
    expect((del.parentElement as HTMLElement).style.flexWrap).toBe('wrap')
    expect((del.parentElement?.parentElement as HTMLElement).style.flexWrap).toBe('wrap')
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

  // Sweep 2026-12-30 20:54: moving a card with the keyboard
  // (Enter on its move button) unmounted the focused button and
  // dropped focus to <body>; focus must land on the moved card.
  // Deleting likewise returns focus to the column's + Card button.
  it('keyboard move/delete keep focus instead of dropping to body', async () => {
    vi.mocked(updateBoardCard).mockResolvedValue({} as never)
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Manual card')).toBeTruthy()
    const move = screen.getAllByRole('button', { name: '→ running' })[0]
    move.focus()
    fireEvent.click(move)
    await vi.waitFor(() => {
      expect(document.activeElement?.getAttribute('data-card-id')).toBe('m1')
    })
    const cardEl = document.querySelector('[data-card-id="m1"]') as HTMLElement
    const del = [...cardEl.querySelectorAll('button')]
      .find(b => /^(Delete|حذف)$/.test(b.textContent?.trim() ?? '')) as HTMLElement
    del.focus()
    fireEvent.click(del)
    await vi.waitFor(() => {
      expect(document.activeElement?.getAttribute('data-add-card-column')).toBe('running')
    })
  })

  // Sweep 2026-12-31 03:54: Escape did not close the add-card modal
  // (every other modal closes) and Cancel dropped focus to <body>.
  it('Escape closes the add-card modal and focus returns to + Card', async () => {
    render(<BoardsSection companyId="c1" myRole="owner" />)
    expect(await screen.findByText('Manual card')).toBeTruthy()
    fireEvent.click(screen.getAllByRole('button', { name: /\+ (Card|بطاقة)/ })[0])
    expect(await screen.findByRole('dialog')).toBeTruthy()
    fireEvent.keyDown(window, { key: 'Escape' })
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await vi.waitFor(() => {
      expect(document.activeElement?.getAttribute('data-add-card-column')).toBe('planned')
    })
  })

  // Cycle hunt 2026-12-30 23:54: board tabs had no tab semantics and
  // ignored arrow keys, unlike Meetings & growth.
  it('board tabs expose tab semantics and arrows move+select', async () => {
    render(<BoardsSection companyId="c1" myRole="owner" />)
    const tabs = await screen.findAllByRole('tab')
    expect(tabs).toHaveLength(4)
    expect(tabs[0].getAttribute('aria-selected')).toBe('true')
    tabs[0].focus()
    fireEvent.keyDown(tabs[0], { key: 'ArrowRight' })
    expect(document.activeElement).toBe(tabs[1])
    expect(tabs[1].getAttribute('aria-selected')).toBe('true')
    fireEvent.keyDown(tabs[1], { key: 'End' })
    expect(document.activeElement).toBe(tabs[3])
    fireEvent.keyDown(tabs[3], { key: 'Home' })
    expect(document.activeElement).toBe(tabs[0])
  })
})

describe('BoardsSection add-card whitespace focus (sweep 2026-12-31 08:36)', () => {
  it('focuses the title input', async () => {
    render(<BoardsSection companyId="c1" myRole="owner" />)
    await screen.findByText('Manual card')
    fireEvent.click(screen.getAllByRole('button', { name: /بطاقة/ })[0])
    const title = document.getElementById('add-card-title-input') as HTMLInputElement
    fireEvent.change(title, { target: { value: '   ' } })
    const submit = screen.getAllByRole('button').find(b => b.textContent?.includes('إضافة') && b !== document.activeElement)
    fireEvent.click(submit!)
    expect(document.activeElement?.id).toBe('add-card-title-input')
  })
})

describe('BoardsSection card drag (sweep 2026-12-31 08:36)', () => {
  // Manual cards could only move via footer buttons; mouse drag
  // did nothing. Task-generated cards stay non-draggable.
  it('dragging a manual card to another column moves it', async () => {
    vi.mocked(updateBoardCard).mockResolvedValue({} as never)
    render(<BoardsSection companyId="c1" myRole="owner" />)
    await screen.findByText('Manual card')
    const card = document.querySelector('[data-card-id="m1"]') as HTMLElement
    const taskCard = document.querySelector('[data-card-id="task_t1"]') as HTMLElement
    expect(card.draggable).toBe(true)
    expect(taskCard.draggable).toBe(false)
    const data: Record<string, string> = {}
    const dataTransfer = { setData: (k: string, v: string) => { data[k] = v }, getData: (k: string) => data[k] || '', effectAllowed: '' }
    fireEvent.dragStart(card, { dataTransfer })
    const done = document.querySelector('[data-board-column="done"]') as HTMLElement
    fireEvent.dragOver(done, { dataTransfer })
    fireEvent.drop(done, { dataTransfer })
    expect(updateBoardCard).toHaveBeenCalledWith('c1', 'm1', { column: 'done' })
  })
})
