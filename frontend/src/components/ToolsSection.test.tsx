import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, waitFor, fireEvent } from '@testing-library/react'
import { ToolsSection } from './ToolsSection'
import { initI18n } from '../i18n'

// Mock localStorage
const localStorageStore: Record<string, string> = {}
const localStorageMock = {
  getItem: vi.fn((key: string) => localStorageStore[key] || null),
  setItem: vi.fn((key: string, value: string) => {
    localStorageStore[key] = value
  }),
  removeItem: vi.fn((key: string) => {
    delete localStorageStore[key]
  }),
  clear: vi.fn(() => {
    for (const key in localStorageStore) {
      delete localStorageStore[key]
    }
  }),
}

Object.defineProperty(window, 'localStorage', {
  value: localStorageMock,
})

// Mock fetch globally
const mockFetch = vi.fn()
globalThis.fetch = mockFetch

describe('ToolsSection', () => {
  const companyId = 'company-1'

  beforeEach(() => {
    Object.keys(localStorageStore).forEach(key => delete localStorageStore[key])
    localStorageStore['access_token'] = 'mock-access-token'
    localStorageMock.clear()
    mockFetch.mockReset()
  })

  afterEach(() => {
    cleanup()
  })

  it('should render tools list when loaded', async () => {
    // Mock tools list
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            name: 'read_file',
            description: 'Read a file from the filesystem',
            parameters: { type: 'object', properties: { path: { type: 'string' } } },
            permissions: ['filesystem'],
            risk: 'low',
            source: 'builtin',
          },
          {
            name: 'write_file',
            description: 'Write a file to the filesystem',
            parameters: { type: 'object', properties: { path: { type: 'string' }, content: { type: 'string' } } },
            permissions: ['filesystem'],
            risk: 'medium',
            source: 'builtin',
          },
        ],
      })
      // Mock employees list
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' },
        ],
      })
      // Mock grants list
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      // Mock executions list
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      // Mock MCP servers list
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('الأدوات')).toBeInTheDocument()
    })

    // Check tools are rendered
    await waitFor(() => {
      expect(screen.getByText('الأدوات المتاحة')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('read_file')).toBeInTheDocument()
      expect(screen.getByText('write_file')).toBeInTheDocument()
    })

    // Check risk badges
    await waitFor(() => {
      expect(screen.getByText('منخفض')).toBeInTheDocument()
      expect(screen.getByText('متوسط')).toBeInTheDocument()
    })
  })

  it('should render grants section with empty state when no grants', async () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('منح الأدوات')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('لا توجد منح أدوات')).toBeInTheDocument()
    })
  })

  it('should show grant form when button clicked', async () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          { name: 'read_file', description: 'Read a file', parameters: {}, permissions: [], risk: 'low', source: 'builtin' },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'منح أداة' })).toBeInTheDocument()
    })

    const grantButton = screen.getByRole('button', { name: 'منح أداة' })
    grantButton.click()

    await waitFor(() => {
      expect(screen.getByText('منح أداة لموظف')).toBeInTheDocument()
      expect(screen.getByLabelText('الموظف')).toBeInTheDocument()
      expect(screen.getByLabelText('الأداة')).toBeInTheDocument()
    })
    // No raw-JSON constraints field before a tool is chosen
    // (real-use sweep 2026-12-29 08:54): it only applies to
    // non-filesystem/web tools once one is selected.
    expect(screen.queryByText('القيود (JSON) - اختياري')).not.toBeInTheDocument()
  })

  it('should render MCP servers section', async () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('خوادم MCP')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'إضافة خادم' })).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('لا توجد خوادم MCP')).toBeInTheDocument()
    })
  })

  it('should render execution audit log section', async () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('سجل تنفيذ الأدوات')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('لا توجد تنفيذات مسجلة')).toBeInTheDocument()
    })
  })

  it('should render executions when available', async () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            id: 'exec-1',
            company_id: companyId,
            employee_id: 'emp-1',
            task_id: null,
            tool_name: 'read_file',
            args_json: '{}',
            result_json: null,
            status: 'success',
            error: null,
            duration_ms: 150,
            created_at: '2026-01-15T10:30:00Z',
          },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('read_file')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('ناجح')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('150')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('أحمد')).toBeInTheDocument()
    })
  })

  it('should render Arabic text correctly', async () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })

    render(<ToolsSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('الأدوات')).toBeInTheDocument()
      expect(screen.getByText('الأدوات المتاحة')).toBeInTheDocument()
      expect(screen.getByText('منح الأدوات')).toBeInTheDocument()
      expect(screen.getByText('خوادم MCP')).toBeInTheDocument()
      expect(screen.getByText('سجل تنفيذ الأدوات')).toBeInTheDocument()
    })
  })

  it('lets the admin choose restricted (default) or full filesystem access', async () => {
    const tool = { name: 'filesystem.read', description: 'Read a file', parameters: {}, permissions: [], risk: 'high', source: 'builtin' }
    const emp = { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' }
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: async () => [tool] })
      .mockResolvedValueOnce({ ok: true, json: async () => [emp] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      // create grant response
      .mockResolvedValueOnce({ ok: true, json: async () => ({ id: 'g1', employee_id: 'emp-1', tool_name: 'filesystem.read', constraints: '{"access":"full"}', created_at: '' }) })

    render(<ToolsSection companyId={companyId} />)
    await waitFor(() => expect(screen.getByText('منح أداة')).toBeInTheDocument())
    fireEvent.click(screen.getByText('منح أداة'))
    fireEvent.change(screen.getByLabelText('الموظف'), { target: { value: 'emp-1' } })
    fireEvent.change(screen.getByLabelText('الأداة'), { target: { value: 'filesystem.read' } })

    // Restricted is the default and asks for folders.
    expect(screen.getByText('مقيّدة (الافتراضي)')).toBeInTheDocument()
    expect(screen.getByLabelText('المجلدات المسموحة')).toBeInTheDocument()

    // Choosing full permission hides the folder list and warns clearly.
    fireEvent.click(screen.getByText('صلاحية كاملة'))
    expect(screen.queryByLabelText('المجلدات المسموحة')).not.toBeInTheDocument()
    expect(screen.getByText(/ملفات الأسرار وكلمات المرور تظل محظورة/)).toBeInTheDocument()

    fireEvent.click(screen.getByText('منح'))
    await waitFor(() => {
      const post = mockFetch.mock.calls.find((c: any[]) => c[1]?.method === 'POST')
      expect(post).toBeTruthy()
      expect(JSON.parse(post![1].body).constraints).toEqual({ access: 'full' })
    })
  })

  // 22:54 sweep: the grant (and MCP) modal ignored Escape, unlike the
  // other sections' dialogs — phone screenshot showed it stuck open.
  it('closes the grant modal with Escape', async () => {
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })

    render(<ToolsSection companyId={companyId} />)
    await waitFor(() => expect(screen.getByText('منح أداة')).toBeInTheDocument())
    fireEvent.click(screen.getByText('منح أداة'))
    expect(screen.getByText('منح أداة لموظف')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByText('منح أداة لموظف')).not.toBeInTheDocument()
    })
  })

  // Grant edit: PATCH used to be 405 and the row only offered revoke.
  it('edits a grant in the same access form, prefilled, and updates the badge', async () => {
    const tool = { name: 'filesystem.read', description: 'Read a file', parameters: {}, permissions: [], risk: 'high', source: 'builtin' }
    const emp = { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' }
    const grant = { id: 'g1', employee_id: 'emp-1', company_id: companyId, owner_user_id: 'u1', tool_name: 'filesystem.read', constraints: '{"access":"restricted","paths":["/tmp/docs-a"]}', created_at: '' }
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: async () => [tool] })
      .mockResolvedValueOnce({ ok: true, json: async () => [emp] })
      .mockResolvedValueOnce({ ok: true, json: async () => [grant] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      // PATCH response: now full
      .mockResolvedValueOnce({ ok: true, json: async () => ({ ...grant, constraints: '{"access":"full"}' }) })

    render(<ToolsSection companyId={companyId} />)
    await waitFor(() => expect(screen.getByText(/مقيّدة:/)).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: 'تعديل' }))
    expect(screen.getByText('تعديل منح الأداة')).toBeInTheDocument()
    // Employee/tool fixed; restricted folders prefilled.
    expect(screen.getByLabelText('الموظف')).toBeDisabled()
    expect(screen.getByLabelText('الأداة')).toBeDisabled()
    expect((screen.getByLabelText('المجلدات المسموحة') as HTMLTextAreaElement).value).toBe('/tmp/docs-a')

    // Empty restricted is blocked client-side, no request sent.
    fireEvent.change(screen.getByLabelText('المجلدات المسموحة'), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'حفظ' }))
    expect(screen.getByText(/اكتب مجلداً واحداً على الأقل/)).toBeInTheDocument()
    expect(mockFetch.mock.calls.some((c: any[]) => c[1]?.method === 'PATCH')).toBe(false)

    // Switch to full (warning shown) and save via PATCH.
    fireEvent.click(screen.getByText('صلاحية كاملة'))
    expect(screen.getByText(/ملفات الأسرار وكلمات المرور تظل محظورة/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'حفظ' }))
    await waitFor(() => {
      const patch = mockFetch.mock.calls.find((c: any[]) => c[1]?.method === 'PATCH')
      expect(patch).toBeTruthy()
      expect(patch![0]).toContain('/tools/grants/g1')
      expect(JSON.parse(patch![1].body)).toEqual({ constraints: { access: 'full' } })
    })
    // Badge updates in place, modal closed.
    await waitFor(() => expect(screen.queryByText('تعديل منح الأداة')).not.toBeInTheDocument())
    expect(screen.getByText('صلاحية كاملة')).toBeInTheDocument()
    expect(screen.queryByText(/مقيّدة:/)).not.toBeInTheDocument()
  })

  // The grant-row delete button used to say "إلغاء" (Cancel), the same
  // word as the form's close button, hiding that it revokes the grant.
  it('labels the grant revoke button as revoke, not cancel', async () => {
    const tool = { name: 'filesystem.read', description: 'Read a file', parameters: {}, permissions: [], risk: 'high', source: 'builtin' }
    const emp = { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' }
    const grant = { id: 'g1', employee_id: 'emp-1', company_id: companyId, owner_user_id: 'u1', tool_name: 'filesystem.read', constraints: '{"access":"full"}', created_at: '' }
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: async () => [tool] })
      .mockResolvedValueOnce({ ok: true, json: async () => [emp] })
      .mockResolvedValueOnce({ ok: true, json: async () => [grant] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })

    render(<ToolsSection companyId={companyId} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'سحب المنح' })).toBeInTheDocument())
    expect(screen.queryByRole('button', { name: 'إلغاء' })).not.toBeInTheDocument()
  })

  // 04:54 sweep: the restricted-grant badge joined folders with a
  // hardcoded Arabic comma, so the English UI showed
  // "Restricted: /tmp، /tmp/other".
  it('joins restricted grant folders with the locale comma', async () => {
    await initI18n('en')
    try {
      const tool = { name: 'filesystem.read', description: 'Read a file', parameters: {}, permissions: [], risk: 'high', source: 'builtin' }
      const emp = { id: 'emp-1', name: 'Ahmed', role: 'Dev', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' }
      const grant = { id: 'g1', employee_id: 'emp-1', company_id: companyId, owner_user_id: 'u1', tool_name: 'filesystem.read', constraints: '{"access":"restricted","paths":["/tmp/a","/tmp/b"]}', created_at: '' }
      mockFetch
        .mockResolvedValueOnce({ ok: true, json: async () => [tool] })
        .mockResolvedValueOnce({ ok: true, json: async () => [emp] })
        .mockResolvedValueOnce({ ok: true, json: async () => [grant] })
        .mockResolvedValueOnce({ ok: true, json: async () => [] })
        .mockResolvedValueOnce({ ok: true, json: async () => [] })

      render(<ToolsSection companyId={companyId} />)
      await waitFor(() => expect(screen.getByText('Restricted: /tmp/a, /tmp/b')).toBeInTheDocument())
      expect(screen.queryByText(/،/)).not.toBeInTheDocument()
    } finally {
      await initI18n('ar')
    }
  })

  // Sweep 2026-12-29 17:54: grant revoke did confirm, but the message
  // was a bare "Are you sure?" naming neither tool nor employee, so a
  // user with several grants could not tell which one they were
  // revoking. Cancelling must not call the API.
  it('grant revoke confirmation names the tool and employee', async () => {
    const tool = { name: 'filesystem.read', description: 'Read a file', parameters: {}, permissions: [], risk: 'high', source: 'builtin' }
    const emp = { id: 'emp-1', name: 'أحمد', role: 'مطور', system_prompt: null, provider_connection_id: null, provider_model_id: null, status: 'active', created_at: '', updated_at: '' }
    const grant = { id: 'g1', employee_id: 'emp-1', company_id: companyId, owner_user_id: 'u1', tool_name: 'filesystem.read', constraints: '{"access":"full"}', created_at: '' }
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: async () => [tool] })
      .mockResolvedValueOnce({ ok: true, json: async () => [emp] })
      .mockResolvedValueOnce({ ok: true, json: async () => [grant] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    try {
      render(<ToolsSection companyId={companyId} />)
      fireEvent.click(await screen.findByRole('button', { name: 'سحب المنح' }))
      expect(confirmSpy.mock.calls[0][0]).toContain('filesystem.read')
      expect(confirmSpy.mock.calls[0][0]).toContain('أحمد')
      expect(mockFetch.mock.calls.some((c: any[]) => c[1]?.method === 'DELETE')).toBe(false)
    } finally {
      confirmSpy.mockRestore()
    }
  })

  // Sweep 2026-12-29 17:54: the grant/MCP/discovered-tools modals had
  // no role/aria-modal, so the App-level Tab trap (which only guards
  // [aria-modal="true"]) let keyboard focus escape into the page
  // behind the open modal.
  it('grant modal is an aria-modal dialog so Tab stays inside', async () => {
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
    render(<ToolsSection companyId={companyId} />)
    fireEvent.click(await screen.findByRole('button', { name: 'منح أداة' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog.getAttribute('aria-modal')).toBe('true')
  })

  // Sweep 2026-12-31 07:54: grant/MCP dialogs opened without moving
  // focus (it stayed on the covered trigger), and the MCP form's
  // labels were not associated with their inputs.
  it('grant and MCP dialogs take focus; MCP labels are associated', async () => {
    for (let i = 0; i < 5; i++) mockFetch.mockResolvedValueOnce({ ok: true, json: async () => [] })
    render(<ToolsSection companyId={companyId} />)
    const grantOpen = await screen.findByRole('button', { name: 'منح أداة' })
    grantOpen.focus()
    fireEvent.click(grantOpen)
    const employeeSelect = await screen.findByLabelText('الموظف')
    await waitFor(() => expect(document.activeElement).toBe(employeeSelect))
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.activeElement).toBe(grantOpen)

    const mcpOpen = screen.getByRole('button', { name: 'إضافة خادم' })
    mcpOpen.focus()
    fireEvent.click(mcpOpen)
    const nameInput = await screen.findByLabelText('الاسم')
    await waitFor(() => expect(document.activeElement).toBe(nameInput))
    expect(screen.getByLabelText('نوع النقل')).toBeInTheDocument()
    expect(screen.getByLabelText('الأمر')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.activeElement).toBe(mcpOpen)
  })


  // Sweep 2026-12-31 08:36: grant/MCP validation errors left focus
  // on the submit button instead of the first empty field; a
  // whitespace MCP name passed the empty check entirely.
  it('focuses the first empty grant/MCP field on submit error', async () => {
    for (let i = 0; i < 5; i++) mockFetch.mockResolvedValueOnce({ ok: true, json: async () => [] })
    render(<ToolsSection companyId={companyId} />)
    fireEvent.click(await screen.findByRole('button', { name: 'منح أداة' }))
    const employeeSelect = await screen.findByLabelText('الموظف')
    fireEvent.click(screen.getByRole('button', { name: 'منح' }))
    expect(await screen.findByText('اختر موظفاً وأداة')).toBeTruthy()
    expect(document.activeElement).toBe(employeeSelect)
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    fireEvent.click(screen.getByRole('button', { name: 'إضافة خادم' }))
    const nameInput = await screen.findByLabelText('الاسم')
    fireEvent.change(nameInput, { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByText('املأ جميع الحقول المطلوبة')).toBeTruthy()
    expect(document.activeElement).toBe(nameInput)
  })

})
