import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  clearTokens,
  getAccessToken,
  getCurrentUser,
  getRefreshToken,
  isRememberedSession,
  login,
  refreshSession,
  register,
  storeTokens,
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
