import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import { ChatSection } from './ChatSection'
import * as chatApi from '../api/chat'
import * as employeesApi from '../api/employees'

vi.mock('../api/chat', () => ({
  listChatThreads: vi.fn(),
  getChatThread: vi.fn(),
  getThreadMessages: vi.fn(),
  postMessage: vi.fn(),
  isArabicText: (s: string) => /[\u0600-\u06FF]/.test(s),
}))
vi.mock('../api/employees', () => ({ listEmployees: vi.fn() }))
vi.mock('../api/actions', () => ({ executeAgentAction: vi.fn() }))

afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear() })

describe('ChatSection thread preview', () => {
  it('puts a space after the sender label in the last-message preview', async () => {
    vi.mocked(employeesApi.listEmployees).mockResolvedValue([
      { id: 'e1', name: 'Worker One', rank: 'member', status: 'active' },
    ] as never)
    vi.mocked(chatApi.listChatThreads).mockResolvedValue([
      {
        id: 't1', company_id: 'c1', employee_id: 'e1', user_id: 'u1', title: null,
        is_active: true, last_message_at: '2026-12-29T00:00:00Z',
        messages: [{
          id: 'm1', thread_id: 't1', role: 'employee',
          content: 'Sweep result: the work is done.', is_visible: true,
          created_at: '2026-12-29T00:00:00Z',
        }],
        created_at: '2026-12-29T00:00:00Z', updated_at: '2026-12-29T00:00:00Z',
      },
    ] as never)
    render(<ChatSection companyId="c1" myRole="owner" userId="u1" />)
    // Preview must read "Worker One: Sweep result…" (or the Arabic label
    // equivalent), never the stuck-together "Worker One:Sweep result…".
    const preview = await screen.findByText(/Sweep result: the work is done\./)
    expect(preview.textContent).toMatch(/:\s+Sweep result/)
    expect(preview.textContent).not.toContain(':Sweep')
  })
})

describe('ChatSection attachment paste (sweep 2026-12-29 11:54)', () => {
  it('warns instead of silently ignoring a pasted image, composer is dir=auto', async () => {
    const { fireEvent } = await import('@testing-library/react')
    vi.mocked(employeesApi.listEmployees).mockResolvedValue([
      { id: 'e1', name: 'Worker One', rank: 'member', status: 'active' },
    ] as never)
    vi.mocked(chatApi.listChatThreads).mockResolvedValue([
      {
        id: 't1', company_id: 'c1', employee_id: 'e1', user_id: 'u1', title: null,
        is_active: true, last_message_at: '2026-12-29T00:00:00Z', messages: [],
        created_at: '2026-12-29T00:00:00Z', updated_at: '2026-12-29T00:00:00Z',
      },
    ] as never)
    vi.mocked(chatApi.getThreadMessages).mockResolvedValue([] as never)
    window.HTMLElement.prototype.scrollIntoView = vi.fn()
    const toasts: string[] = []
    const onToast = (e: Event) => toasts.push((e as CustomEvent).detail.message)
    window.addEventListener('nexus-toast', onToast)
    try {
      render(<ChatSection companyId="c1" myRole="owner" userId="u1" />)
      const threads = await screen.findAllByText('Worker One')
      fireEvent.click(threads[0])
      const box = await screen.findByPlaceholderText(/Enter/)
      expect(box.getAttribute('dir')).toBe('auto')
      const file = new File(['x'], 'pasted.png', { type: 'image/png' })
      fireEvent.paste(box, { clipboardData: { files: [file] } })
      expect(toasts.some(m => m.includes('المحادثة نصية فقط') || m.includes('text-only'))).toBe(true)
      // Plain text paste stays untouched (no warning).
      toasts.length = 0
      fireEvent.paste(box, { clipboardData: { files: [] } })
      expect(toasts).toHaveLength(0)
    } finally {
      window.removeEventListener('nexus-toast', onToast)
    }
  })
})

describe('ChatSection empty state (sweep 2026-12-29 17:54)', () => {
  it('points at the employee buttons below, not a sidebar employee list', async () => {
    vi.mocked(employeesApi.listEmployees).mockResolvedValue([
      { id: 'e1', name: 'Worker One', rank: 'member', status: 'active' },
    ] as never)
    vi.mocked(chatApi.listChatThreads).mockResolvedValue([] as never)
    render(<ChatSection companyId="c1" myRole="owner" userId="u1" />)
    expect(await screen.findByText(/الأزرار بالأسفل|buttons below/)).toBeInTheDocument()
    expect(screen.queryByText(/من الشريط الجانبي، اختر موظفًا|From the sidebar, select an employee/)).not.toBeInTheDocument()
  })
})

describe('ChatSection IME composition (cycle hunt 2026-12-30 22:56)', () => {
  it('Enter confirming an IME composition does not send', async () => {
    const { fireEvent } = await import('@testing-library/react')
    vi.mocked(employeesApi.listEmployees).mockResolvedValue([
      { id: 'e1', name: 'Worker One', rank: 'member', status: 'active' },
    ] as never)
    vi.mocked(chatApi.listChatThreads).mockResolvedValue([
      {
        id: 't1', company_id: 'c1', employee_id: 'e1', user_id: 'u1', title: null,
        is_active: true, last_message_at: '2026-12-30T00:00:00Z', messages: [],
        created_at: '2026-12-30T00:00:00Z', updated_at: '2026-12-30T00:00:00Z',
      },
    ] as never)
    vi.mocked(chatApi.getThreadMessages).mockResolvedValue([] as never)
    window.HTMLElement.prototype.scrollIntoView = vi.fn()
    render(<ChatSection companyId="c1" myRole="owner" userId="u1" />)
    const threads = await screen.findAllByText('Worker One')
    fireEvent.click(threads[0])
    const box = await screen.findByPlaceholderText(/Enter/)
    fireEvent.change(box, { target: { value: 'composing' } })
    fireEvent.keyDown(box, { key: 'Enter', isComposing: true })
    expect(chatApi.postMessage).not.toHaveBeenCalled()
    expect((box as HTMLTextAreaElement).value).toBe('composing')
  })
})

describe('ChatSection send focus (mega hunt cycle 8)', () => {
  it('returns focus to the composer after sending', async () => {
    const { fireEvent, waitFor } = await import('@testing-library/react')
    vi.mocked(employeesApi.listEmployees).mockResolvedValue([
      { id: 'e1', name: 'Worker One', rank: 'member', status: 'active' },
    ] as never)
    const thread = {
      id: 't1', company_id: 'c1', employee_id: 'e1', user_id: 'u1', title: null,
      is_active: true, last_message_at: '2026-12-31T00:00:00Z', messages: [],
      created_at: '2026-12-31T00:00:00Z', updated_at: '2026-12-31T00:00:00Z',
    }
    vi.mocked(chatApi.listChatThreads).mockResolvedValue([thread] as never)
    vi.mocked(chatApi.getThreadMessages).mockResolvedValue([] as never)
    vi.mocked(chatApi.postMessage).mockResolvedValue({
      id: 'm2', thread_id: 't1', role: 'employee', content: 'ok',
      is_visible: true, created_at: '2026-12-31T00:00:01Z',
    } as never)
    vi.mocked(chatApi.getChatThread).mockResolvedValue(thread as never)
    window.HTMLElement.prototype.scrollIntoView = vi.fn()
    render(<ChatSection companyId="c1" myRole="owner" userId="u1" />)
    const threads = await screen.findAllByText('Worker One')
    fireEvent.click(threads[0])
    const box = await screen.findByPlaceholderText(/Enter/)
    fireEvent.change(box, { target: { value: 'hello' } })
    ;(box as HTMLElement).focus()
    fireEvent.keyDown(box, { key: 'Enter' })
    await waitFor(() => expect(chatApi.postMessage).toHaveBeenCalled())
    await waitFor(() => expect(document.activeElement).toBe(box))
  })
})

describe('ChatSection new-chat dialog (sweep 2026-12-31 07:54)', () => {
  it('takes focus on open, Escape closes and returns focus to the trigger', async () => {
    const { fireEvent, waitFor } = await import('@testing-library/react')
    vi.mocked(employeesApi.listEmployees).mockResolvedValue([
      { id: 'e1', name: 'Worker One', role: 'Dev', rank: 'member', status: 'active' },
    ] as never)
    vi.mocked(chatApi.listChatThreads).mockResolvedValue([] as never)
    render(<ChatSection companyId="c1" myRole="owner" userId="u1" />)
    const open = (await screen.findAllByRole('button', { name: /محادثة جديدة|New Chat/ }))[0]
    open.focus()
    fireEvent.click(open)
    const dialog = await screen.findByRole('dialog')
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true))
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.activeElement).toBe(open)
  })
})
