import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  clearTokens,
  getAccessToken,
  getCurrentUser,
  getRefreshToken,
  isRememberedSession,
  login,
  logout,
  refreshSession,
  register,
  storeTokens,
  apiFetch,
  authFetch,
  updateOnboarding,
} from './auth'

const mockFetch = vi.fn()
globalThis.fetch = mockFetch

function jsonResponse(body: unknown, ok = true, status = 200) {
  return { ok, status, json: async () => body }
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  mockFetch.mockReset()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('remember-me token storage', () => {
  it('checked stores tokens in localStorage only', () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    expect(localStorage.getItem('access_token')).toBe('a1')
    expect(localStorage.getItem('refresh_token')).toBe('r1')
    expect(sessionStorage.getItem('access_token')).toBeNull()
    expect(sessionStorage.getItem('refresh_token')).toBeNull()
    expect(getAccessToken()).toBe('a1')
    expect(isRememberedSession()).toBe(true)
  })

  it('unchecked stores tokens in sessionStorage only and clears local copies', () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    storeTokens({ access_token: 'a2', refresh_token: 'r2', token_type: 'bearer' }, false)
    expect(localStorage.getItem('access_token')).toBeNull()
    expect(localStorage.getItem('refresh_token')).toBeNull()
    expect(sessionStorage.getItem('access_token')).toBe('a2')
    expect(sessionStorage.getItem('refresh_token')).toBe('r2')
    expect(getRefreshToken()).toBe('r2')
    expect(isRememberedSession()).toBe(false)
  })

  it('clearTokens removes both storages', () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, false)
    localStorage.setItem('access_token', 'stale')
    clearTokens()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })
})

describe('login/register send the remember-me choice', () => {
  it('login unchecked sends remember_me=false and stores session-only', async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        access_token: 'a',
        refresh_token: 'r',
        token_type: 'bearer',
        remember_me: false,
      }),
    )
    await login('owner@example.com', 'password123', false)
    const body = String(mockFetch.mock.calls[0][1].body)
    expect(body).toContain('remember_me=false')
    expect(sessionStorage.getItem('refresh_token')).toBe('r')
    expect(localStorage.getItem('refresh_token')).toBeNull()
  })

  it('register checked sends remember_me=true and stores persistently', async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        access_token: 'a',
        refresh_token: 'r',
        token_type: 'bearer',
        remember_me: true,
      }),
    )
    await register('owner@example.com', 'password123', true)
    const body = JSON.parse(String(mockFetch.mock.calls[0][1].body))
    expect(body.remember_me).toBe(true)
    expect(localStorage.getItem('refresh_token')).toBe('r')
    expect(sessionStorage.getItem('refresh_token')).toBeNull()
  })
})

describe('refreshSession', () => {
  it('rotates into the same (session-only) storage', async () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, false)
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        access_token: 'a2',
        refresh_token: 'r2',
        token_type: 'bearer',
        remember_me: false,
      }),
    )
    await expect(refreshSession()).resolves.toBe(true)
    expect(JSON.parse(String(mockFetch.mock.calls[0][1].body))).toEqual({
      refresh_token: 'r1',
    })
    expect(sessionStorage.getItem('access_token')).toBe('a2')
    expect(sessionStorage.getItem('refresh_token')).toBe('r2')
    expect(localStorage.getItem('refresh_token')).toBeNull()
  })

  it('clears tokens when the server rejects the refresh token', async () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    mockFetch.mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, false, 401))
    await expect(refreshSession()).resolves.toBe(false)
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('keeps tokens when refresh fails transiently (offline/5xx/429)', async () => {
    // Real-use sweep 2026-12-29 08:54: reloading while offline used
    // to clear a remembered session permanently.
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    mockFetch.mockResolvedValueOnce(jsonResponse({ detail: 'busy' }, false, 503))
    await expect(refreshSession()).resolves.toBe(false)
    expect(getAccessToken()).toBe('a1')
    expect(getRefreshToken()).toBe('r1')
    mockFetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(refreshSession()).resolves.toBe(false)
    expect(getRefreshToken()).toBe('r1')
  })

  it('getCurrentUser carries the HTTP status so callers keep tokens on 5xx', async () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    mockFetch.mockResolvedValueOnce(jsonResponse({ detail: 'busy' }, false, 503))
    await expect(getCurrentUser()).rejects.toMatchObject({ status: 503 })
    expect(getRefreshToken()).toBe('r1')
  })

  it('getCurrentUser refreshes first when only a refresh token remains', async () => {
    localStorage.setItem('refresh_token', 'r1')
    mockFetch
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: 'a2',
          refresh_token: 'r2',
          token_type: 'bearer',
          remember_me: true,
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          id: 'u1',
          email: 'owner@example.com',
          is_active: true,
          is_admin: true,
          created_at: '2026-12-26T00:00:00Z',
          updated_at: '2026-12-26T00:00:00Z',
        }),
      )
    const user = await getCurrentUser()
    expect(user.email).toBe('owner@example.com')
    expect(String(mockFetch.mock.calls[0][0])).toContain('/auth/refresh')
    expect(localStorage.getItem('access_token')).toBe('a2')
  })
})

describe('account-state contract', () => {
  it('login response carries user/default_company/onboarding through', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      access_token: 'a', refresh_token: 'r', token_type: 'bearer', remember_me: true,
      default_company_id: 'c1', onboarding_should_show: false,
      user: {
        id: 'u1', email: 'owner@example.com', is_active: true, is_admin: true,
        created_at: '', updated_at: '', default_company_id: 'c1',
        default_company: { id: 'c1', name: 'Acme', my_role: 'owner' },
        company_count: 1, has_company: true,
        onboarding: { status: 'completed', should_show: false, path: 'done' },
      },
    }))
    const data = await login('owner@example.com', 'password123', true)
    expect(data.default_company_id).toBe('c1')
    expect(data.user?.has_company).toBe(true)
    expect(data.user?.onboarding?.should_show).toBe(false)
  })

  it('updateOnboarding PATCHes /auth/me/onboarding', async () => {
    localStorage.setItem('access_token', 'a1')
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'in_progress', should_show: true, path: 'new', step: 3, used_before: false,
    }))
    const r = await updateOnboarding({ step: 3, used_before: false })
    expect(r.path).toBe('new')
    expect(String(mockFetch.mock.calls[0][0])).toContain('/auth/me/onboarding')
    expect(mockFetch.mock.calls[0][1].method).toBe('PATCH')
    expect(JSON.parse(String(mockFetch.mock.calls[0][1].body))).toEqual({ step: 3, used_before: false })
  })
})

describe('logout revokes the server session', () => {
  it('POSTs /auth/logout with refresh token + Bearer and clears local tokens', async () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    mockFetch.mockResolvedValueOnce(jsonResponse({ ok: true }))
    await logout()
    expect(String(mockFetch.mock.calls[0][0])).toContain('/auth/logout')
    expect(mockFetch.mock.calls[0][1].method).toBe('POST')
    expect(JSON.parse(String(mockFetch.mock.calls[0][1].body))).toEqual({
      refresh_token: 'r1',
    })
    const headers = mockFetch.mock.calls[0][1].headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer a1')
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('still clears the local session when offline (fetch rejects)', async () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, false)
    mockFetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(logout()).resolves.toBeUndefined()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('still clears the local session on a server error response', async () => {
    storeTokens({ access_token: 'a1', refresh_token: 'r1', token_type: 'bearer' }, true)
    mockFetch.mockResolvedValueOnce(jsonResponse({ detail: 'busy' }, false, 503))
    await expect(logout()).resolves.toBeUndefined()
    expect(getRefreshToken()).toBeNull()
  })

  it('with only an access token, sends no body (sid identifies the session)', async () => {
    localStorage.setItem('access_token', 'a1')
    mockFetch.mockResolvedValueOnce(jsonResponse({ ok: true }))
    await logout()
    expect(mockFetch.mock.calls[0][1].body).toBeUndefined()
    const headers = mockFetch.mock.calls[0][1].headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer a1')
    expect(getAccessToken()).toBeNull()
  })

  it('does not call the server when there is no session', async () => {
    await logout()
    expect(mockFetch).not.toHaveBeenCalled()
  })
})

describe('apiFetch FormData (backup import)', () => {
  it('does not force a JSON Content-Type on multipart bodies', async () => {
    localStorage.setItem('access_token', 'a1')
    mockFetch.mockResolvedValueOnce(jsonResponse({ restart_required: true }))
    const form = new FormData()
    form.append('file', new Blob(['zip-bytes']), 'backup.zip')
    await apiFetch('/updates/import', { method: 'POST', body: form })
    const headers = mockFetch.mock.calls[0][1].headers as Record<string, string>
    expect(headers['Content-Type']).toBeUndefined()
    expect(headers.Authorization).toBe('Bearer a1')
  })

  it('still sends JSON Content-Type for plain bodies', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ ok: true }))
    await apiFetch('/companies', { method: 'POST', body: JSON.stringify({ name: 'x' }) })
    const headers = mockFetch.mock.calls[0][1].headers as Record<string, string>
    expect(headers['Content-Type']).toBe('application/json')
  })
})

describe('authFetch silent refresh (mega hunt cycle 6)', () => {
  it('retries a raw-fetch module call once after refreshing an expired access token', async () => {
    storeTokens({ access_token: 'old', refresh_token: 'r1', token_type: 'bearer' }, true)
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ detail: 'Not authenticated' }, false, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'new', refresh_token: 'r2', token_type: 'bearer' }))
      .mockResolvedValueOnce(jsonResponse({ id: 'c1', name: 'ExpiryCo' }, true, 201))
    const { createCompany } = await import('./companies')
    const company = await createCompany('ExpiryCo', '')
    expect(company.id).toBe('c1')
    expect(mockFetch).toHaveBeenCalledTimes(3)
    const retryHeaders = mockFetch.mock.calls[2][1].headers as Record<string, string>
    expect(retryHeaders.Authorization).toBe('Bearer new')
  })

  it('dispatches session-expired only when the retry also 401s', async () => {
    storeTokens({ access_token: 'old', refresh_token: 'r1', token_type: 'bearer' }, true)
    const on = vi.fn()
    window.addEventListener('nexus-session-expired', on)
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ detail: 'Not authenticated' }, false, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'new', refresh_token: 'r2', token_type: 'bearer' }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Not authenticated' }, false, 401))
    const r = await authFetch('/companies', { headers: { Authorization: 'Bearer old' } })
    expect(r.status).toBe(401)
    expect(on).toHaveBeenCalledTimes(1)
    window.removeEventListener('nexus-session-expired', on)
  })
})
