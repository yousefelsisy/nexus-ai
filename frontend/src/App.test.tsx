import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { render, screen, waitFor, cleanup, fireEvent } from '@testing-library/react'
import App, { sectionDocumentTitle } from './App'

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

describe('App', () => {
  beforeEach(() => {
    // Clear store before each test
    Object.keys(localStorageStore).forEach(key => delete localStorageStore[key])
    localStorageMock.clear()
  })

  afterEach(() => {
    cleanup()
    mockFetch.mockReset()
  })

  it('should render login page when not authenticated', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument()
    })

    expect(screen.getByLabelText('البريد الإلكتروني')).toBeInTheDocument()
    expect(screen.getByLabelText('كلمة المرور')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'تسجيل الدخول' })).toBeInTheDocument()
  })

  // Sweep 2026-12-29 09:54: editing the hash to #companies after a
  // failed sign-in landed a signed-out visitor in the app shell
  // ("Not authenticated" sections, Create-company button).
  it('signed-out hash edit stays on the login page', async () => {
    mockFetch.mockRejectedValue(new Error('Not authenticated'))
    render(<App />)
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument()
    })
    window.location.hash = '#companies'
    fireEvent(window, new HashChangeEvent('hashchange'))
    fireEvent(window, new PopStateEvent('popstate'))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument()
    })
    expect(screen.queryByText('Not authenticated')).toBeNull()
    window.location.hash = ''
  })

  it('should display app title in login page', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    render(<App />)

    await waitFor(() => {
      expect(screen.getByText('نيكسوس آي')).toBeInTheDocument()
    })
  })

  it('should show register form when clicking register link', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument()
    })

    const registerLink = screen.getByText('التسجيل')
    fireEvent.click(registerLink)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'إنشاء حساب جديد' })).toBeInTheDocument()
      expect(screen.getByLabelText('تأكيد كلمة المرور')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'إنشاء حساب' })).toBeInTheDocument()
    })
  })

  it('defaults to LTR English on a fresh install', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    const { container } = render(<App />)

    await waitFor(() => {
      expect(screen.getByText('نيكسوس آي')).toBeInTheDocument()
    })

    const appContainer = container.querySelector('.page')
    expect(appContainer).toHaveAttribute('dir', 'ltr')
    expect(appContainer).toHaveAttribute('lang', 'en')
  })
})

describe('Login Form', () => {
  beforeEach(() => {
    Object.keys(localStorageStore).forEach(key => delete localStorageStore[key])
    localStorageMock.clear()
  })

  afterEach(() => {
    cleanup()
    mockFetch.mockReset()
  })

  it('should render login form with correct labels', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    render(<App />)

    await waitFor(() => {
      expect(screen.getByLabelText('البريد الإلكتروني')).toBeInTheDocument()
      expect(screen.getByLabelText('كلمة المرور')).toBeInTheDocument()
    })
  })

  it('should show login button', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'تسجيل الدخول' })).toBeInTheDocument()
    })
  })

  it('should switch to register form', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Not authenticated'))

    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument()
    })

    const registerLink = screen.getByText('التسجيل')
    fireEvent.click(registerLink)

    await waitFor(() => {
      expect(screen.getByLabelText('البريد الإلكتروني')).toBeInTheDocument()
      expect(screen.getByLabelText('تأكيد كلمة المرور')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'إنشاء حساب' })).toBeInTheDocument()
    })
  })
})

describe('Companies List', () => {
  beforeEach(() => {
    Object.keys(localStorageStore).forEach(key => delete localStorageStore[key])
    localStorageMock.clear()
  })

  afterEach(() => {
    cleanup()
    mockFetch.mockReset()
  })

  it('should render companies after authentication', async () => {
    // Set a mock token in localStorage
    localStorageStore['access_token'] = 'mock-access-token'
    // Returning user who finished Getting Started: the full page must
    // not block the shell.
    localStorageStore['nexus-getting-started-v1:user-1'] = JSON.stringify({
      status: 'completed', step: 1, usedBefore: true, language: 'ar', theme: 'light',
      companyId: null, companyName: '', providerId: null, employeeId: null,
      lanEnabled: false, lanPort: 8000,
    })

    // Mock the auth.me call
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        id: 'user-1',
        email: 'test@example.com',
        is_active: true,
        is_admin: true,
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      }),
    })

    // Mock the companies list call
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => [],
    })

    render(<App />)

    await waitFor(() => {
      expect(screen.getAllByText('الشركات').length).toBeGreaterThan(0)
      // Grouped sidebar + top bar search (2026-12-27 redesign)
      expect(screen.getAllByText('العمل').length).toBeGreaterThan(0)
      expect(screen.getAllByText('المكتب').length).toBeGreaterThan(0)
      expect(screen.getByLabelText('بحث شامل')).toBeInTheDocument()
      expect(document.querySelector('.page-transition')).toBeTruthy()
    })
  })

  it('existing company is selected/unlocked on login, no onboarding, no Virtual Companies tagline', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    // No wizard progress at all (new device): the account already
    // has a company, so onboarding must not appear and the company
    // must be selected without recreating anything.
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-9', email: 'owner@example.com', is_active: true,
          is_admin: true, created_at: '', updated_at: '',
          default_company_id: 'company-9',
          default_company: { id: 'company-9', name: 'Existing Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => ([{
          id: 'company-9', name: 'Existing Co', description: null,
          status: 'active', created_at: '', updated_at: '', my_role: 'owner',
        }]) }
      }
      if (/\/(projects|tasks|employees)(\?|$)/.test(String(url))) {
        return { ok: true, json: async () => [] }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })

    render(<App />)

    await waitFor(() => {
      expect(screen.getAllByText('Existing Co').length).toBeGreaterThan(0)
    })
    // Company-only nav unlocked.
    const tasks = screen.getByRole('button', { name: /المهام/ })
    expect(tasks).not.toBeDisabled()
    // Brand: name only, tagline gone entirely.
    expect(screen.getByRole('heading', { name: 'NEXUS AI' })).toBeInTheDocument()
    expect(screen.queryByText('شركات افتراضية')).toBeNull()
    expect(screen.queryByText(/Virtual Companies/i)).toBeNull()
    // No onboarding for a returning account.
    expect(screen.queryByText('مرحبًا بك في NEXUS AI')).toBeNull()
    // Selection persisted per account.
    expect(localStorageStore['selectedCompany:user-9']).toBe('"company-9"')
    // Logout control present in the sidebar footer.
    expect(screen.getByRole('button', { name: 'تسجيل الخروج' })).toBeInTheDocument()
  })

  it('manual hash edit switches section in the same tab', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-11', email: 'owner@example.com', is_active: true,
          is_admin: true, created_at: '', updated_at: '',
          default_company_id: 'company-11',
          default_company: { id: 'company-11', name: 'Hash Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => ([{
          id: 'company-11', name: 'Hash Co', description: null,
          status: 'active', created_at: '', updated_at: '', my_role: 'owner',
        }]) }
      }
      if (/\/(projects|tasks|employees)(\?|$)/.test(String(url))) {
        return { ok: true, json: async () => [] }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })
    window.location.hash = ''
    render(<App />)
    await waitFor(() => {
      expect(screen.getAllByText('Hash Co').length).toBeGreaterThan(0)
    })
    window.location.hash = '#settings'
    fireEvent(window, new HashChangeEvent('hashchange'))
    await waitFor(() => {
      expect(document.getElementById('settings-language')).toBeTruthy()
    })
    window.location.hash = ''
  })

  // Sweep 2026-12-30 12:54: browser Back with the Ctrl+K palette
  // open changed the page behind it, palette left floating.
  it('hash navigation closes the command palette', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-12', email: 'owner@example.com', is_active: true,
          is_admin: true, created_at: '', updated_at: '',
          default_company_id: 'company-12',
          default_company: { id: 'company-12', name: 'Palette Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => ([{
          id: 'company-12', name: 'Palette Co', description: null,
          status: 'active', created_at: '', updated_at: '', my_role: 'owner',
        }]) }
      }
      if (/\/(projects|tasks|employees)(\?|$)/.test(String(url))) {
        return { ok: true, json: async () => [] }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })
    window.location.hash = ''
    render(<App />)
    await waitFor(() => {
      expect(screen.getAllByText('Palette Co').length).toBeGreaterThan(0)
    })
    fireEvent.click(screen.getByLabelText('بحث شامل'))
    await waitFor(() => {
      expect(document.querySelector('.palette')).toBeTruthy()
    })
    window.location.hash = '#settings'
    fireEvent(window, new HashChangeEvent('hashchange'))
    await waitFor(() => {
      expect(document.querySelector('.palette')).toBeNull()
      expect(document.getElementById('settings-language')).toBeTruthy()
    })
    window.location.hash = ''
  })

  // Sweep 2026-12-30 17:54: the mobile nav drawer ignored Escape
  // and stayed open over the new section after hash navigation.
  it('mobile nav drawer closes on Escape and on hash navigation', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-13', email: 'owner@example.com', is_active: true,
          is_admin: true, created_at: '', updated_at: '',
          default_company_id: 'company-13',
          default_company: { id: 'company-13', name: 'Drawer Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => ([{
          id: 'company-13', name: 'Drawer Co', description: null,
          status: 'active', created_at: '', updated_at: '', my_role: 'owner',
        }]) }
      }
      if (/\/(projects|tasks|employees)(\?|$)/.test(String(url))) {
        return { ok: true, json: async () => [] }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })
    window.location.hash = ''
    const { container } = render(<App />)
    await waitFor(() => {
      expect(screen.getAllByText('Drawer Co').length).toBeGreaterThan(0)
    })
    const menuBtn = screen.getByLabelText('القائمة')
    fireEvent.click(menuBtn)
    await waitFor(() => {
      expect(container.querySelector('.mobile-nav-open')).toBeTruthy()
      expect(menuBtn).toHaveAttribute('aria-expanded', 'true')
      // Mega hunt cycle 6: focus moves into the drawer nav, not
      // left on Menu tabbing through the page behind the backdrop.
      expect(document.activeElement?.closest('.app-header')).toBeTruthy()
      expect(document.activeElement?.classList.contains('nav_button')).toBe(true)
    })
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(container.querySelector('.mobile-nav-open')).toBeNull()
      expect(menuBtn).toHaveAttribute('aria-expanded', 'false')
      expect(document.activeElement).toBe(menuBtn)
    })
    fireEvent.click(menuBtn)
    await waitFor(() => {
      expect(container.querySelector('.mobile-nav-open')).toBeTruthy()
    })
    window.location.hash = '#settings'
    fireEvent(window, new HashChangeEvent('hashchange'))
    await waitFor(() => {
      expect(container.querySelector('.mobile-nav-open')).toBeNull()
    })
    window.location.hash = ''
  })

  // Mega hunt 2026-12-31 cycle 6: #nonexistent/#OFFICE2D left the
  // URL naming a section not on screen; collapsed nav buttons had
  // only a title, no aria-label.
  it('normalises unknown/wrong-case hashes and labels collapsed nav', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-14', email: 'owner@example.com', is_active: true,
          is_admin: true, created_at: '', updated_at: '',
          default_company_id: 'company-14',
          default_company: { id: 'company-14', name: 'HashNorm Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => ([{
          id: 'company-14', name: 'HashNorm Co', description: null,
          status: 'active', created_at: '', updated_at: '', my_role: 'owner',
        }]) }
      }
      if (/\/(projects|tasks|employees)(\?|$)/.test(String(url))) {
        return { ok: true, json: async () => [] }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })
    window.location.hash = ''
    const { container } = render(<App />)
    await waitFor(() => {
      expect(screen.getAllByText('HashNorm Co').length).toBeGreaterThan(0)
    })
    window.location.hash = '#nonexistent'
    fireEvent(window, new HashChangeEvent('hashchange'))
    await waitFor(() => {
      expect(window.location.hash).not.toBe('#nonexistent')
    })
    window.location.hash = '#SETTINGS'
    fireEvent(window, new HashChangeEvent('hashchange'))
    await waitFor(() => {
      expect(document.getElementById('settings-language')).toBeTruthy()
      expect(window.location.hash).toBe('#settings')
    })
    const collapseBtn = container.querySelector('.sidebar-collapse-btn') as HTMLElement
    fireEvent.click(collapseBtn)
    await waitFor(() => {
      expect(container.querySelector('.sidebar-collapsed')).toBeTruthy()
    })
    const navBtns = [...container.querySelectorAll('.nav_button')]
    expect(navBtns.length).toBeGreaterThan(5)
    for (const b of navBtns) expect(b.getAttribute('aria-label')?.trim()).toBeTruthy()
    window.location.hash = ''
  })

  it('default_company unlocks immediately even when the company list fails', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-10', email: 'owner@example.com', is_active: true,
          is_admin: true, created_at: '', updated_at: '',
          default_company_id: 'company-10',
          default_company: { id: 'company-10', name: 'Default Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: false, status: 500, json: async () => ({ detail: 'boom' }) }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })
    render(<App />)
    await waitFor(() => {
      expect(screen.getAllByText('Default Co').length).toBeGreaterThan(0)
    })
    expect(screen.getByRole('button', { name: /المهام/ })).not.toBeDisabled()
    expect(screen.queryByText('مرحبًا بك في NEXUS AI')).toBeNull()
  })

  it('wizard auto-opens iff onboarding.should_show (path=new: no used-before)', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-11', email: 'new@example.com', is_active: false,
          is_admin: false, created_at: '', updated_at: '',
          default_company_id: null, default_company: null,
          company_count: 0, has_company: false,
          onboarding: { status: 'pending', should_show: true, path: 'new', step: 0, used_before: false },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => [] }
      }
      return { ok: true, json: async () => ({ status: 'in_progress', should_show: true, path: 'new' }) }
    })
    render(<App />)
    await waitFor(() => {
      expect(screen.getByText('مرحبًا بك في NEXUS AI')).toBeInTheDocument()
    })
    // Later account: guided setup only, never the returning question.
    expect(screen.queryByText('هل استخدمت البرنامج من قبل؟')).toBeNull()
  })

  it('sectionDocumentTitle names the section in the tab title', () => {
    expect(sectionDocumentTitle('tasks')).toContain('· NEXUS AI')
    expect(sectionDocumentTitle('tasks')).not.toBe('NEXUS AI')
    expect(sectionDocumentTitle('settings')).not.toBe(sectionDocumentTitle('tasks'))
    expect(sectionDocumentTitle('login')).toBe('NEXUS AI')
  })
})

describe('App shortcuts behind panels (cycle hunt 2026-12-31 00:21)', () => {
  afterEach(() => { cleanup(); mockFetch.mockReset(); document.querySelectorAll('.notif-panel,.language-dropdown').forEach(e => e.remove()) })
  it('Alt+T does not navigate while notifications/language panel is open', async () => {
    localStorageStore['access_token'] = 'mock-access-token'
    mockFetch.mockImplementation(async (url: string) => {
      if (String(url).includes('/auth/me')) {
        return { ok: true, json: async () => ({
          id: 'user-21', email: 'owner@example.com', is_active: true, is_admin: true,
          created_at: '', updated_at: '', default_company_id: 'company-21',
          default_company: { id: 'company-21', name: 'Panel Co', my_role: 'owner' },
          company_count: 1, has_company: true,
          onboarding: { status: 'completed', should_show: false, path: 'done' },
        }) }
      }
      if (String(url).endsWith('/companies')) {
        return { ok: true, json: async () => ([{ id: 'company-21', name: 'Panel Co', description: null, status: 'active', created_at: '', updated_at: '', my_role: 'owner' }]) }
      }
      return { ok: true, json: async () => ({ items: [], count: 0, members: [], my_role: 'owner' }) }
    })
    window.location.hash = '#dashboard'
    render(<App />)
    await waitFor(() => expect(screen.getAllByText('Panel Co').length).toBeGreaterThan(0))
    for (const cls of ['notif-panel', 'language-dropdown']) {
      const panel = document.createElement('div'); panel.className = cls; document.body.appendChild(panel)
      fireEvent.keyDown(window, { key: 't', altKey: true })
      expect(window.location.hash).not.toBe('#tasks')
      panel.remove()
    }
    fireEvent.keyDown(window, { key: 't', altKey: true })
    await waitFor(() => expect(window.location.hash).toBe('#tasks'))
  })
})
