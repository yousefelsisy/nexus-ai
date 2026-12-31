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
  ['GET', '/marketplace/skills-store', {
    items: [{
      id: 'globex/big:skills/video/SKILL.md', name: 'video-editor', slug: 'video-editor',
      description: 'Edit videos well', repo: 'globex/big-skills',
      repo_url: 'https://github.com/globex/big-skills', skill_path: 'skills/video/SKILL.md',
      skill_url: 'https://github.com/globex/big-skills/blob/main/skills/video/SKILL.md',
      stars: 999, forks: 50, license: 'Apache-2.0', updated_at: null,
      vetting_status: 'ok', vetting_findings: [], installed: false,
    }],
    total_repositories: 10, repositories_scanned: 2, cached: false, stale: false,
    fetched_at: '2026-12-25T00:00:00Z', token_required: false,
    rate_limit: { remaining: 9, reset_at: null },
  }],
  ['POST', '/marketplace/install-skill', { id: 'sk9', name: 'video-editor' }],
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
    // Sweep 2026-12-29 19:54: approve was clickable on a draft meeting
    // (no action items yet) and after approval, with no feedback.
    expect(screen.getByRole('button', { name: 'الموافقة على بنود العمل' })).toBeDisabled()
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
    // GitHub skills store: star-ranked card with license + explicit install.
    expect(await screen.findByText('video-editor')).toBeTruthy()
    expect(screen.getByText(/999/)).toBeTruthy()
    expect(screen.getByText('Apache-2.0')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'تثبيت بعد الفحص' }))
    await waitFor(() => expect(mockFetch.mock.calls.some(
      ([url, opts]) => String(url).includes('/marketplace/install-skill') && opts?.method === 'POST',
    )).toBe(true))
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

  // Sweep 2026-12-29 09:54: a non-image file in visual memory got a
  // broken preview and failed only at save. Reject on pick.
  it('rejects a non-image file in visual memory on pick', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    fireEvent.click(screen.getByRole('tab', { name: 'الذاكرة البصرية' }))
    expect(await screen.findByText('لا توجد ذكريات بصرية بعد')).toBeTruthy()
    const input = document.getElementById('f7-v-file') as HTMLInputElement
    const txt = new File(['hello'], 'notes.txt', { type: 'text/plain' })
    fireEvent.change(input, { target: { files: [txt] } })
    expect((await screen.findAllByText('اختر صورة أولًا')).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'حفظ الذاكرة البصرية' })).toBeDisabled()
  })

  // Sweep 2026-12-31 06:54: Save was silently disabled until an image
  // was picked, with nothing saying why.
  it('explains why visual-memory Save is disabled before picking an image', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    fireEvent.click(screen.getByRole('tab', { name: 'الذاكرة البصرية' }))
    expect(await screen.findByText('لا توجد ذكريات بصرية بعد')).toBeTruthy()
    const save = screen.getByRole('button', { name: 'حفظ الذاكرة البصرية' })
    expect(save).toBeDisabled()
    expect(save.getAttribute('aria-describedby')).toBe('f7-v-hint')
    expect(document.getElementById('f7-v-hint')?.textContent).toContain('اختر صورة أولًا')
  })

  // Sweep 2026-12-31 06:54: a denied notification permission read
  // "Rejected" and Enable stayed clickable even though the browser
  // never re-prompts after a denial.
  it('shows blocked guidance and disables Enable when permission is denied', async () => {
    vi.stubGlobal('Notification', { permission: 'denied', requestPermission: vi.fn() })
    try {
      routeFetch(base)
      render(<Features7Section companyId="c1" />)
      await screen.findByText('اجتماع التسعير')
      fireEvent.click(screen.getByRole('tab', { name: 'الإشعارات' }))
      expect(await screen.findByText(/محظورة من إعدادات المتصفح/)).toBeTruthy()
      expect(screen.getByText(/متوقف/)).toBeTruthy()
      expect(screen.getByRole('button', { name: 'تفعيل إشعارات المتصفح' })).toBeDisabled()
    } finally {
      vi.unstubAllGlobals()
    }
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

  it('meeting participant label is not block-stacked over its checkbox', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    const name = await screen.findByText('سارة')
    // Inline display:block overrode the flex checkbox-label rule and
    // stacked the name under the box.
    expect((name as HTMLElement).style.display).not.toBe('block')
    expect(name.querySelector('input[type="checkbox"]')).toBeTruthy()
  })

  // Sweep 2026-12-29 19:54 minor: with many employees the meeting
  // participant picker was a long unsearchable checkbox list.
  it('participant picker is searchable with many employees, selection stays visible', async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ id: `e${i}`, name: `Employee ${i}` }))
    routeFetch([['GET', '/employees', many], ...base.slice(1)])
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    const search = screen.getByRole('searchbox', { name: 'بحث' })
    // Select Employee 1 first, then filter to Employee 11: the selected
    // participant must stay visible so the choice is never hidden.
    fireEvent.click(screen.getByLabelText(/Employee 1$/))
    fireEvent.change(search, { target: { value: 'Employee 11' } })
    expect(screen.getByLabelText(/Employee 11$/)).toBeTruthy()
    expect(screen.getByLabelText(/Employee 1$/)).toBeTruthy()
    expect(screen.queryByLabelText(/Employee 2$/)).toBeNull()
    fireEvent.change(search, { target: { value: 'zzzz' } })
    expect(screen.getByLabelText(/Employee 1$/)).toBeTruthy()
    expect(screen.queryByLabelText(/Employee 11$/)).toBeNull()
  })

  it('skills store timeout shows an error with retry instead of scanning forever', async () => {
    let storeCalls = 0
    mockFetch.mockImplementation(async (url: string) => {
      if (url.includes('/marketplace/skills-store')) {
        storeCalls += 1
        if (storeCalls === 1) throw new DOMException('timed out', 'TimeoutError')
        return {
          ok: true, status: 200, blob: async () => new Blob(),
          json: async () => ({
            items: [], total_repositories: 0, repositories_scanned: 0,
            cached: false, stale: false, fetched_at: '', token_required: false,
            rate_limit: { remaining: null, reset_at: null },
          }),
        }
      }
      if (url.includes('/employees')) {
        return { ok: true, status: 200, json: async () => [], blob: async () => new Blob() }
      }
      if (url.includes('/meetings')) {
        return { ok: true, status: 200, json: async () => [], blob: async () => new Blob() }
      }
      if (url.includes('/marketplace')) {
        return {
          ok: true, status: 200, blob: async () => new Blob(),
          json: async () => ({ employee_templates: [], skills: [] }),
        }
      }
      return { ok: true, status: 200, json: async () => [], blob: async () => new Blob() }
    })
    render(<Features7Section companyId="c1" />)
    fireEvent.click(await screen.findByRole('tab', { name: 'السوق' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('انتهت المهلة')
    fireEvent.click(screen.getByRole('button', { name: 'إعادة المحاولة' }))
    await waitFor(() => expect(storeCalls).toBe(2))
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  })

  // Sweep 2026-12-30 16:54: creating a meeting with no participant
  // showed "Choose at least one participant" with a Retry button that
  // only reloads the tab. Validation errors get no Retry; load
  // failures keep it.
  it('meeting validation error offers no useless Retry button', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    fireEvent.change(document.getElementById('f7-m-title')!, { target: { value: 'اجتماع بلا مشاركين' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء الاجتماع' }))
    expect(await screen.findByText('اختر مشاركًا واحدًا على الأقل')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'إعادة المحاولة' })).toBeNull()
  })

  // Sweep 2026-12-31 07:54: a whitespace-only meeting title was sent
  // to the backend and the generic error landed focus on the page
  // heading instead of the title field.
  it('whitespace meeting title focuses the title field', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    const title = document.getElementById('f7-m-title')!
    fireEvent.change(title, { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء الاجتماع' }))
    expect(await screen.findByText('املأ جميع الحقول المطلوبة')).toBeTruthy()
    expect(document.activeElement).toBe(title)
  })

  it('load failure still offers Retry', async () => {
    mockFetch.mockImplementation(async () => ({
      ok: false, status: 500, json: async () => ({ detail: 'backend down' }),
    }))
    render(<Features7Section companyId="c1" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('backend down')
    expect(screen.getByRole('button', { name: 'إعادة المحاولة' })).toBeTruthy()
  })

  it('shows an error state when the backend rejects', async () => {
    mockFetch.mockImplementation(async () => ({
      ok: false, status: 500, json: async () => ({ detail: 'backend down' }),
    }))
    render(<Features7Section companyId="c1" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('backend down')
  })
})

describe('Features7Section tab arrows (cycle 2026-12-30 23:33)', () => {
  beforeEach(() => { localStorage.setItem('access_token', 'mock-token'); mockFetch.mockReset() })
  afterEach(() => cleanup())

  it('ArrowRight moves to and selects the next tab', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    const tabs = await screen.findAllByRole('tab')
    expect(tabs).toHaveLength(7)
    tabs[0].focus()
    fireEvent.keyDown(tabs[0], { key: 'ArrowRight' })
    await waitFor(() => expect(tabs[1].getAttribute('aria-selected')).toBe('true'))
    expect(document.activeElement).toBe(tabs[1])
    fireEvent.keyDown(tabs[1], { key: 'End' })
    await waitFor(() => expect(tabs[6].getAttribute('aria-selected')).toBe('true'))
    expect(document.activeElement).toBe(tabs[6])
  })
})

describe('Features7Section schedule delete focus (cycle hunt 2026-12-31 00:21)', () => {
  beforeEach(() => { localStorage.setItem('access_token', 'mock-token'); mockFetch.mockReset() })
  afterEach(() => cleanup())
  it('focus lands on the next schedule delete button, not body', async () => {
    let deleted = false
    routeFetch([
      ['DELETE', '/schedules/s1', {}],
      ...base,
    ])
    const orig = mockFetch.getMockImplementation()
    mockFetch.mockImplementation(async (url: string, opts?: { method?: string }) => {
      if ((opts?.method || 'GET') === 'DELETE' && url.includes('/schedules/')) deleted = true
      if (url.includes('/schedules') && (opts?.method || 'GET') === 'GET') {
        const rows = deleted
          ? [{ id: 's2', title: 'ثانٍ', enabled: true, time: '10:00' }]
          : [{ id: 's1', title: 'أول', enabled: true, time: '09:00' }, { id: 's2', title: 'ثانٍ', enabled: true, time: '10:00' }]
        return { ok: true, status: 200, json: async () => rows, blob: async () => new Blob() }
      }
      return orig!(url, opts)
    })
    const { container } = render(<Features7Section companyId="c1" />)
    const tabs = await screen.findAllByRole('tab')
    fireEvent.click(tabs[1])
    await waitFor(() => expect(container.querySelectorAll('[data-schedule-delete]').length).toBe(2))
    const first = container.querySelector('[data-schedule-delete]') as HTMLElement
    first.focus()
    fireEvent.click(first)
    await waitFor(() => expect(container.querySelectorAll('[data-schedule-delete]').length).toBe(1))
    await waitFor(() => expect(document.activeElement).toBe(container.querySelector('[data-schedule-delete]')))
  })

  // Sweep 2026-12-31 08:36: a whitespace schedule title/prompt
  // round-tripped to a generic 422 and focus landed on the heading.
  it('rejects a whitespace schedule title locally and focuses it', async () => {
    routeFetch(base)
    render(<Features7Section companyId="c1" />)
    await screen.findByText('اجتماع التسعير')
    fireEvent.click(screen.getByRole('tab', { name: 'يوم العمل والتقرير الصباحي' }))
    expect(await screen.findByText('متابعة صباحية')).toBeTruthy()
    const title = document.getElementById('f7-sch-title') as HTMLInputElement
    fireEvent.change(title, { target: { value: '   ' } })
    fireEvent.change(document.getElementById('f7-sch-prompt')!, { target: { value: '   ' } })
    fireEvent.change(document.getElementById('f7-sch-employee')!, { target: { value: 'e1' } })
    fireEvent.click(document.querySelector('[data-schedule-create]')!)
    expect((await screen.findAllByText('لا يمكن ترك هذا الحقل فارغًا.')).length).toBeGreaterThan(0)
    expect(document.activeElement).toBe(title)
    expect(mockFetch.mock.calls.some(
      ([url, opts]) => String(url).includes('/schedules') && opts?.method === 'POST',
    )).toBe(false)
  })

})
