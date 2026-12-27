import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { render, screen, waitFor, cleanup, fireEvent } from '@testing-library/react'
import App from './App'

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
})