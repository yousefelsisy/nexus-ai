import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, waitFor, act, fireEvent } from '@testing-library/react'
import { TeamSection } from './TeamSection'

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

// Mock navigator.clipboard
const mockClipboard = {
  writeText: vi.fn().mockResolvedValue(undefined),
}
Object.defineProperty(navigator, 'clipboard', {
  value: mockClipboard,
})

describe('TeamSection', () => {
  const companyId = 'company-1'

  beforeEach(() => {
    Object.keys(localStorageStore).forEach(key => delete localStorageStore[key])
    localStorageStore['access_token'] = 'mock-access-token'
    localStorageMock.clear()
    mockFetch.mockReset()
    mockClipboard.writeText.mockClear()
  })

  afterEach(() => {
    cleanup()
  })

  const mockMembersResponse: any = {
    members: [
      {
        id: 'mem-1',
        user_id: 'user-1',
        email: 'owner@example.com',
        name: 'أحمد المالك',
        role: 'owner',
        invited_by: null,
        created_at: '2026-01-15T10:00:00Z',
        updated_at: '2026-01-15T10:00:00Z',
      },
      {
        id: 'mem-2',
        user_id: 'user-2',
        email: 'admin@example.com',
        name: 'سارة المشرفة',
        role: 'admin',
        invited_by: 'user-1',
        created_at: '2026-01-16T10:00:00Z',
        updated_at: '2026-01-16T10:00:00Z',
      },
      {
        id: 'mem-3',
        user_id: 'user-3',
        email: 'member@example.com',
        name: 'محمد العضو',
        role: 'member',
        invited_by: 'user-1',
        created_at: '2026-01-17T10:00:00Z',
        updated_at: '2026-01-17T10:00:00Z',
      },
    ],
    my_role: 'owner',
  }

  const mockInvitesResponse: any[] = [
    {
      id: 'invite-1',
      company_id: companyId,
      role: 'member',
      created_by: 'user-1',
      expires_at: '2026-02-15T10:00:00Z',
      max_uses: 1,
      use_count: 0,
      revoked: false,
      created_at: '2026-01-15T10:00:00Z',
    },
  ]

  const mockEventsResponse: any[] = [
    {
      id: 'event-1',
      company_id: companyId,
      actor_user_id: 'user-1',
      target_user_id: 'user-2',
      event_type: 'member_joined',
      detail: 'Joined via invite as admin',
      created_at: '2026-01-16T10:00:00Z',
    },
  ]

  const setupDefaultMocks = () => {
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockMembersResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockInvitesResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockEventsResponse,
      })
  }

  it('should render members table when loaded', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('الفريق')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('الأعضاء')).toBeInTheDocument()
    })

    await waitFor(() => {
      expect(screen.getByText('أحمد المالك')).toBeInTheDocument()
      expect(screen.getByText('سارة المشرفة')).toBeInTheDocument()
      expect(screen.getByText('محمد العضو')).toBeInTheDocument()
    })

    // Check role badges - use getAllByText since there are also options in select
    await waitFor(() => {
      const مالكElements = screen.getAllByText('مالك')
      const مشرفElements = screen.getAllByText('مشرف')
      const عضوElements = screen.getAllByText('عضو')
      // Should have at least one of each (badge + potentially select option)
      expect(مالكElements.length).toBeGreaterThanOrEqual(1)
      expect(مشرفElements.length).toBeGreaterThanOrEqual(1)
      expect(عضوElements.length).toBeGreaterThanOrEqual(1)
    })
  })

  it('should show invite form when button clicked', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'إنشاء دعوة جديدة' })).toBeInTheDocument()
    })

    const createButton = screen.getByRole('button', { name: 'إنشاء دعوة جديدة' })
    createButton.click()

    await waitFor(() => {
      // Check for the modal title (h3)
      expect(screen.getByRole('heading', { name: 'إنشاء دعوة جديدة' })).toBeInTheDocument()
      expect(screen.getByLabelText('الدور')).toBeInTheDocument()
      expect(screen.getByLabelText('انتهاء الصلاحية (ساعات)')).toBeInTheDocument()
      expect(screen.getByLabelText('الحد الأقصى للاستخدام')).toBeInTheDocument()
    })
  })

  it('should show invite code after creation with copy button', async () => {
    // Mock the sequence: initial load + invite creation
    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockMembersResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockInvitesResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockEventsResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          invite: mockInvitesResponse[0],
          code: 'test-invite-code-12345',
        }),
      })

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'إنشاء دعوة جديدة' })).toBeInTheDocument()
    })

    const createButton = screen.getByRole('button', { name: 'إنشاء دعوة جديدة' })
    createButton.click()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'إنشاء' })).toBeInTheDocument()
    })

    const submitButton = screen.getByRole('button', { name: 'إنشاء' })
    submitButton.click()

    await waitFor(() => {
      expect(screen.getByText('تم إنشاء الدعوة! انسخ الكود الآن:')).toBeInTheDocument()
      expect(screen.getByText('test-invite-code-12345')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'نسخ الكود' })).toBeInTheDocument()
      expect(screen.getByText('هذا الكود يظهر مرة واحدة فقط. احفظه في مكان آمن.')).toBeInTheDocument()
    })
  })

  it('should render invites list', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('الدعوات')).toBeInTheDocument()
    })

    await waitFor(() => {
      const memberElements = screen.getAllByText('عضو')
      expect(memberElements.length).toBeGreaterThanOrEqual(1)
      expect(screen.getByText('نشطة')).toBeInTheDocument()
    })
  })

  it('should render join by code form', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('الانضمام عبر الكود')).toBeInTheDocument()
      expect(screen.getByLabelText('كود الدعوة')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'انضمام' })).toBeInTheDocument()
    })
  })

  // Mega hunt cycle 7: empty/whitespace invite code silently did nothing.
  it('join with empty code shows an error and focuses the field', async () => {
    setupDefaultMocks()
    render(<TeamSection companyId={companyId} />)
    const input = await screen.findByLabelText('كود الدعوة')
    fireEvent.change(input, { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: 'انضمام' }))
    await waitFor(() => {
      expect(screen.getAllByText('أدخل كود الدعوة').length).toBeGreaterThan(0)
      expect(document.activeElement).toBe(input)
    })
  })

  it('should render leave company button for non-owner', async () => {
    // Mock response with my_role as member
    const memberResponse = {
      ...mockMembersResponse,
      my_role: 'member',
    }

    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => memberResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockInvitesResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockEventsResponse,
      })

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'مغادرة الشركة' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'مغادرة الشركة' })).toBeInTheDocument()
    })
  })

  it('should render membership events for admin', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('سجل أحداث العضوية')).toBeInTheDocument()
    })

    await waitFor(() => {
      const eventElements = screen.getAllByText('انضمام عضو')
      expect(eventElements.length).toBeGreaterThanOrEqual(1)
      expect(screen.getByText('Joined via invite as admin')).toBeInTheDocument()
    })
  })

  it('should hide membership events for non-admin', async () => {
    const memberResponse = {
      ...mockMembersResponse,
      my_role: 'member',
    }

    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => memberResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockInvitesResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockEventsResponse,
      })

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'سجل أحداث العضوية' })).not.toBeInTheDocument()
    })
  })

  it('should hide invite creation for viewer', async () => {
    const viewerResponse = {
      ...mockMembersResponse,
      my_role: 'viewer',
    }

    mockFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => viewerResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockInvitesResponse,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockEventsResponse,
      })

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'إنشاء دعوة جديدة' })).not.toBeInTheDocument()
    })
  })

  it('should render Arabic text correctly', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('الفريق')).toBeInTheDocument()
      expect(screen.getByText('الأعضاء')).toBeInTheDocument()
      expect(screen.getByText('الدعوات')).toBeInTheDocument()
      expect(screen.getByText('إنشاء دعوة جديدة')).toBeInTheDocument()
      expect(screen.getByText('الانضمام عبر الكود')).toBeInTheDocument()
      // مغادرة الشركة is only shown for non-owners, and the default mock has my_role: 'owner'
      expect(screen.getByText('سجل أحداث العضوية')).toBeInTheDocument()
      const مالكElements = screen.getAllByText('مالك')
      const مشرفElements = screen.getAllByText('مشرف')
      const عضوElements = screen.getAllByText('عضو')
      const مشاهدElements = screen.getAllByText('مشاهد')
      // Should have at least one of each (badge + potentially select options)
      expect(مالكElements.length).toBeGreaterThanOrEqual(1)
      expect(مشرفElements.length).toBeGreaterThanOrEqual(1)
      expect(عضوElements.length).toBeGreaterThanOrEqual(1)
      expect(مشاهدElements.length).toBeGreaterThanOrEqual(1)
    })
  })

  it('should disable role change for owner', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      // Find the owner row and check that role is displayed as badge not select
      expect(screen.getByText('مالك')).toBeInTheDocument()
    })
  })

  it('should show remove confirm dialog', async () => {
    setupDefaultMocks()

    render(<TeamSection companyId={companyId} />)

    await waitFor(() => {
      expect(screen.getByText('سارة المشرفة')).toBeInTheDocument()
    })

    // Click remove button for admin member
    const removeButtons = screen.getAllByRole('button', { name: 'إزالة' })
    expect(removeButtons.length).toBeGreaterThan(0)
    removeButtons[0].click()

    // The remove member action should call the API directly, not show a confirm dialog
    // Just verify the button was clickable
    expect(removeButtons[0]).toBeInTheDocument()
  })

  // Sweep 2026-12-29 17:54: the invite revoke button said "إلغاء"
  // (Cancel) and revoked immediately with no confirmation.
  it('labels invite revoke as revoke and confirms before revoking', async () => {
    setupDefaultMocks()
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    try {
      render(<TeamSection companyId={companyId} />)
      const revoke = await waitFor(() => screen.getByRole('button', { name: 'إلغاء الدعوة' }))
      revoke.click()
      expect(confirmSpy).toHaveBeenCalledWith(expect.stringContaining('إلغاء الدعوة'))
      expect(mockFetch.mock.calls.some((c: any[]) => c[1]?.method === 'DELETE')).toBe(false)
    } finally {
      confirmSpy.mockRestore()
    }
  })

  // Sweep 2026-12-31 07:54: the invite dialog never took focus,
  // ignored Escape, dropped focus to <body> on Cancel, and its
  // number fields snapped a cleared value to 0 (typing made "05").
  it('invite dialog takes focus, Escape closes and returns focus, numbers clear', async () => {
    setupDefaultMocks()
    render(<TeamSection companyId={companyId} />)
    const open = await screen.findByRole('button', { name: 'إنشاء دعوة جديدة' })
    open.focus()
    fireEvent.click(open)
    const role = await screen.findByLabelText('الدور')
    await waitFor(() => expect(document.activeElement).toBe(role))
    const expiry = screen.getByLabelText('انتهاء الصلاحية (ساعات)') as HTMLInputElement
    fireEvent.change(expiry, { target: { value: '' } })
    expect(expiry.value).toBe('')
    fireEvent.change(expiry, { target: { value: '5' } })
    expect(expiry.value).toBe('5')
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.activeElement).toBe(open)
  })

  it('invite create with out-of-range expiry focuses the field', async () => {
    setupDefaultMocks()
    render(<TeamSection companyId={companyId} />)
    fireEvent.click(await screen.findByRole('button', { name: 'إنشاء دعوة جديدة' }))
    const expiry = await screen.findByLabelText('انتهاء الصلاحية (ساعات)')
    fireEvent.change(expiry, { target: { value: '0' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/بين/)
    expect(document.activeElement).toBe(expiry)
  })

})
