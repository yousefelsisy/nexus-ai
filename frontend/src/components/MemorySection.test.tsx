import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, waitFor, fireEvent, act } from '@testing-library/react'
import { MemorySection } from './MemorySection'

const mockFetch = vi.fn()
globalThis.fetch = mockFetch

const mem = (over: Record<string, unknown> = {}) => ({
  id: 'm1',
  owner_user_id: 'u1',
  company_id: 'company-1',
  employee_id: null,
  task_id: null,
  scope: 'company',
  title: 'سياسة الشحن',
  content: 'سعر التوصيل 60 جنيه والدفع عند الاستلام',
  pinned: true,
  archived: false,
  expires_at: null,
  source: 'manual',
  created_at: '2026-12-18T00:00:00',
  updated_at: '2026-12-18T00:00:00',
  ...over,
})

function routeFetch(handlers: Record<string, unknown>) {
  mockFetch.mockImplementation(async (url: string, opts?: { method?: string }) => {
    const method = opts?.method || 'GET'
    for (const [key, value] of Object.entries(handlers)) {
      const [m, frag] = key.split(' ')
      if (method === m && url.includes(frag)) {
        return { ok: true, json: async () => value }
      }
    }
    return { ok: true, json: async () => [] }
  })
}

describe('MemorySection', () => {
  beforeEach(() => {
    localStorage.setItem('access_token', 'mock-token')
    mockFetch.mockReset()
  })
  afterEach(() => cleanup())

  it('renders memories with scope and pinned badges', async () => {
    routeFetch({ 'GET /memory?company_id': [mem()], 'GET /employees': [] })
    render(<MemorySection companyId="company-1" />)
    expect(await screen.findByText('سياسة الشحن')).toBeTruthy()
    expect(screen.getByText('سعر التوصيل 60 جنيه والدفع عند الاستلام')).toBeTruthy()
    expect(screen.getAllByText('شركة').length).toBeGreaterThan(0)
    expect(screen.getAllByText('مثبّتة').length).toBeGreaterThan(0)
  })

  it('shows empty state', async () => {
    routeFetch({ 'GET /memory': [], 'GET /employees': [] })
    render(<MemorySection companyId="company-1" />)
    expect(await screen.findByText('لا توجد ذكريات بعد.')).toBeTruthy()
  })

  it('search calls the FTS endpoint', async () => {
    routeFetch({
      'GET /memory/search': { results: [mem()], total: 1 },
      'GET /memory': [],
      'GET /employees': [],
    })
    render(<MemorySection companyId="company-1" />)
    await screen.findByText('لا توجد ذكريات بعد.')
    fireEvent.change(screen.getByLabelText('بحث في الذاكرة'), { target: { value: 'التوصيل' } })
    fireEvent.click(screen.getByText('بحث'))
    expect(await screen.findByText('سياسة الشحن')).toBeTruthy()
    expect(mockFetch.mock.calls.some(([u]) => String(u).includes('/memory/search'))).toBe(true)
  })

  it('create submits a company memory', async () => {
    routeFetch({ 'POST /memory': mem(), 'GET /memory': [], 'GET /employees': [] })
    render(<MemorySection companyId="company-1" />)
    await screen.findByText('لا توجد ذكريات بعد.')
    fireEvent.change(screen.getByLabelText('العنوان'), { target: { value: 'عنوان' } })
    fireEvent.change(screen.getByLabelText('المحتوى'), { target: { value: 'محتوى' } })
    fireEvent.click(screen.getByText('إضافة'))
    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, o]) => String(u).endsWith('/memory') && o?.method === 'POST',
      )
      expect(post).toBeTruthy()
      expect(JSON.parse(post![1].body)).toMatchObject({
        title: 'عنوان',
        scope: 'company',
        company_id: 'company-1',
      })
    })
  })

  it('pin button toggles pin state', async () => {
    routeFetch({
      'POST /memory/m1/pin': mem({ pinned: false }),
      'GET /memory?company_id': [mem()],
      'GET /employees': [],
    })
    render(<MemorySection companyId="company-1" />)
    fireEvent.click(await screen.findByText('إلغاء التثبيت'))
    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(([u]) => String(u).includes('/memory/m1/pin?pinned=false')),
      ).toBe(true)
    })
  })

  it('delete is undoable: API call only after the undo window', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    routeFetch({
      'DELETE /memory/m1': { message: 'ok' },
      'GET /memory?company_id': [mem()],
      'GET /employees': [],
    })
    render(<MemorySection companyId="company-1" />)
    fireEvent.click(await screen.findByText('حذف'))
    // Item is gone locally, but nothing was deleted on the server yet.
    expect(
      mockFetch.mock.calls.some(
        ([u, o]) => String(u).includes('/memory/m1') && o?.method === 'DELETE',
      ),
    ).toBe(false)
    await act(async () => { vi.advanceTimersByTime(9000) })
    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(
          ([u, o]) => String(u).includes('/memory/m1') && o?.method === 'DELETE',
        ),
      ).toBe(true)
    })
    vi.useRealTimers()
  })
})

// Regression (sweep 2026-12-28 17:54): the empty-title validation banner
// offered "Retry", which only reloads memories. No Retry for validation.
describe('MemorySection validation error', () => {
  beforeEach(() => {
    localStorage.setItem('access_token', 'mock-token')
    mockFetch.mockReset()
  })
  afterEach(() => cleanup())

  it('shows no Retry button when title/content are empty', async () => {
    routeFetch({ 'GET /memory?company_id': [], 'GET /employees': [] })
    render(<MemorySection companyId="company-1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'إضافة' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('املأ جميع الحقول المطلوبة')
    expect(screen.queryByRole('button', { name: 'إعادة المحاولة' })).toBeNull()
    // Sweep 2026-12-31 07:54: focus lands on the first empty field.
    expect(document.activeElement).toBe(document.getElementById('memory-title'))
  })
})

describe('MemorySection search no-match (mega 2026-12-31)', () => {
  beforeEach(() => { localStorage.setItem('access_token', 'mock-token'); mockFetch.mockReset() })
  afterEach(() => cleanup())
  it('says no results (not "no memories yet") and clearing restores the list', async () => {
    routeFetch({ 'GET /memory/search': { results: [], total: 0 }, 'GET /memory?company_id': [mem()], 'GET /employees': [] })
    render(<MemorySection companyId="company-1" />)
    expect(await screen.findByText('سياسة الشحن')).toBeTruthy()
    const input = screen.getByPlaceholderText(/ابحث في الذاكرة/)
    fireEvent.change(input, { target: { value: 'zzz' } })
    fireEvent.click(screen.getByRole('button', { name: 'بحث' }))
    expect(await screen.findByText('لا نتائج')).toBeTruthy()
    fireEvent.change(input, { target: { value: '' } })
    expect(await screen.findByText('سياسة الشحن')).toBeTruthy()
  })
})
