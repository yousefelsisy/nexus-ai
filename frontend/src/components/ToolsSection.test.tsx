import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, waitFor } from '@testing-library/react'
import { ToolsSection } from './ToolsSection'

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
})