import { beforeEach, describe, expect, it, vi } from 'vitest'
import { archiveCompany, deleteCompany, restoreCompany } from './companies'

const mockFetch = vi.fn()
globalThis.fetch = mockFetch

beforeEach(() => {
  localStorage.clear()
  mockFetch.mockReset()
  mockFetch.mockResolvedValue({ ok: true, json: async () => ({ id: 'c1' }) })
})

describe('company delete vs archive contract', () => {
  it('DELETE is the hard delete endpoint', async () => {
    await deleteCompany('c1')
    expect(String(mockFetch.mock.calls[0][0])).toContain('/companies/c1')
    expect(mockFetch.mock.calls[0][1].method).toBe('DELETE')
  })

  it('archive is its own POST, not DELETE', async () => {
    await archiveCompany('c1')
    expect(String(mockFetch.mock.calls[0][0])).toContain('/companies/c1/archive')
    expect(mockFetch.mock.calls[0][1].method).toBe('POST')
  })

  it('restore is PATCH status=active', async () => {
    await restoreCompany('c1')
    expect(String(mockFetch.mock.calls[0][0])).toContain('/companies/c1')
    expect(mockFetch.mock.calls[0][1].method).toBe('PATCH')
    expect(JSON.parse(String(mockFetch.mock.calls[0][1].body))).toEqual({ status: 'active' })
  })
})
