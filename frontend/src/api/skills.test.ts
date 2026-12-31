import { afterEach, describe, expect, it, vi } from 'vitest'
import { importSkillZip } from './skills'

vi.mock('./auth', () => ({
  apiFetch: vi.fn(),
  // Mega hunt cycle 6: raw-fetch modules go through authFetch.
  authFetch: (url: string, options?: RequestInit) => fetch(url, options),
  getAccessToken: () => 'test-token',
}))

afterEach(() => vi.unstubAllGlobals())

describe('importSkillZip error handling', () => {
  it('shows the API detail, not the raw JSON envelope', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false,
      status: 422,
      json: async () => ({
        detail: 'File is not a zip file',
        error: { code: 'validation_failed', message: 'File is not a zip file', correlation_id: 'abc-123' },
      }),
    })))
    await expect(importSkillZip('co1', new File(['x'], 'bad.txt')))
      .rejects.toThrow('File is not a zip file')
    await expect(importSkillZip('co1', new File(['x'], 'bad.txt')))
      .rejects.not.toThrow(/correlation_id|detail/)
  })

  it('falls back to a generic message for non-JSON errors', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false,
      status: 500,
      json: async () => { throw new Error('not json') },
    })))
    await expect(importSkillZip('co1', new File(['x'], 'bad.zip')))
      .rejects.toThrow('Request failed 500')
  })
})
