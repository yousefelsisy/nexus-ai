import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react'
import { Features7Section } from './Features7Section'

const mockFetch = vi.fn()
globalThis.fetch = mockFetch

type Handler = [string, string, unknown]
function routeFetch(handlers: Handler[]) {
  mockFetch.mockImplementation(async (url: string, opts?: { method?: string }) => {
    const method = opts?.method || 'GET'
    for (const [m, frag, value] of handlers) {
      if (method === m && url.includes(frag)) {
        return { ok: true, status: 200, json: async () => value, blob: async () => new Blob() }
      }
    }
    return { ok: true, status: 200, json: async () => [], blob: async () => new Blob() }
  })
}

const base: Handler[] = [
  ['GET', '/employees', [{ id: 'e1', name: 'سارة' }]],
  ['GET', '/meetings', [{ id: 'm1', title: 'اجتماع التسعير', status: 'draft', agenda: 'مراجعة الأسعار' }]],
  ['GET', '/schedules', [{ id: 's1', title: 'متابعة صباحية', enabled: true, time: '09:00' }]],
  ['GET', '/morning-report', { summary: 'كل شيء على ما يرام' }],
  ['GET', '/marketplace', {
    employee_templates: [{ id: 'tpl1', name: 'مسؤول مبيعات', description: 'يبيع الأحذية' }],
    skills: [{ id: 'sk1', name: 'مهارة الشحن', url: 'https://example.com/skill' }],
  }],
  ['GET', '/visual-memories', []],
  ['GET', '/notifications', [{ id: 'n1', title: 'تنبيه مهم', body: 'نص التنبيه' }]],
  ['GET', '/simulations', [{ id: 'sim1', title: 'رفع السعر', scenario: 'ماذا لو؟', recommendation: 'مبيعات أقل' }]],
  ['POST', '/companies/from-template/retail-cod', { company_id: 'c9', company: { id: 'c9', name: 'Retail COD Store' } }],
  ['POST', '/marketplace/employee-template', { id: 'e9' }],
  ['POST', '/notifications/n1/read', { id: 'n1', read: true }],
]

describe('Features7Section', () => {
  beforeEach(() => { localStorage.setItem('access_token', 'mock-token'); mockFetch.mockReset() })
  afterEach(() => cleanup())

  it('renders meetings tab with participants and meeting actions', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    expect(await screen.findByText('اجتماع التسعير')).toBeTruthy()
    expect(screen.getByText('سارة')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'تشغيل الاجتماع' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'الموافقة على بنود العمل' })).toBeTruthy()
    expect(screen.getAllByRole('tab')).toHaveLength(7)
  })

  it('switches through workday, marketplace, visual and simulation tabs', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')

    fireEvent.click(screen.getByRole('tab', { name: 'يوم العمل والتقرير الصباحي' }))
    expect(await screen.findByText('متابعة صباحية')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'عرض التقرير الصباحي' }))
    expect(await screen.findByText('كل شيء على ما يرام')).toBeTruthy()

    fireEvent.click(screen.getByRole('tab', { name: 'السوق' }))
    expect(await screen.findByText('مسؤول مبيعات')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'إضافة هذا الموظف' }))
    await waitFor(() => expect(mockFetch.mock.calls.some(
      ([url, opts]) => String(url).includes('/marketplace/employee-template') && opts?.method === 'POST',
    )).toBe(true))

    fireEvent.click(screen.getByRole('tab', { name: 'الذاكرة البصرية' }))
    expect(await screen.findByText('لا توجد ذكريات بصرية بعد')).toBeTruthy()

    fireEvent.click(screen.getByRole('tab', { name: 'المحاكاة' }))
    expect(await screen.findByText('رفع السعر')).toBeTruthy()
    expect(screen.getByText('مبيعات أقل')).toBeTruthy()
  })

  it('creates the retail COD template company and offers to open it', async () => {
    routeFetch(base)
    const onCreated = vi.fn()
    render(<Features7Section companyId="c1" onCompanyCreated={onCreated} />)
    await screen.findByText('اجتماع التسعير')
    fireEvent.click(screen.getByRole('tab', { name: 'قالب متجر دفع عند الاستلام' }))
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء شركة المتجر' }))
    const open = await screen.findByRole('button', { name: 'فتح الشركة الجديدة' })
    fireEvent.click(open)
    expect(onCreated).toHaveBeenCalledWith('c9')
  })

  it('lists notifications and marks one read', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    fireEvent.click(screen.getByRole('tab', { name: 'الإشعارات' }))
    expect(await screen.findByText('تنبيه مهم')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'وضع علامة مقروء' }))
    await waitFor(() => expect(mockFetch.mock.calls.some(
      ([url, opts]) => String(url).includes('/notifications/n1/read') && opts?.method === 'POST',
    )).toBe(true))
  })

  it('shows an error state when the backend rejects', async () => {
    mockFetch.mockImplementation(async () => ({
      ok: false, status: 500, json: async () => ({ detail: 'backend down' }),
    }))
    render(<Features7Section companyId="c1" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('backend down')
  })
})
