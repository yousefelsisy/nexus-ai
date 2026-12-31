export interface OnboardingPublic {
  status: 'pending' | 'in_progress' | 'skipped' | 'completed' | string
  /** The only auto-open signal: true once per account, never legacy. */
  should_show: boolean
  /** returning_choice only for the first-ever account; later = new. */
  path: 'new' | 'returning_choice' | 'done' | string
  step?: number | null
  used_before?: boolean | null
  completed_at?: string | null
}

export interface DefaultCompanyPublic {
  id: string
  name: string
  my_role: string
}

export interface UserPublic {
  id: string
  email: string
  is_active: boolean
  is_admin: boolean
  created_at: string
  updated_at: string
  /** Unlock company pages immediately on login, no list round trip. */
  default_company_id?: string | null
  default_company?: DefaultCompanyPublic | null
  company_count?: number
  has_company?: boolean
  onboarding?: OnboardingPublic | null
}

export interface AuthResponse {
  access_token: string
  refresh_token: string
  token_type: string
  remember_me?: boolean
  refresh_expires_at?: string | null
  /** Login/register carry account state alongside the tokens. */
  user?: UserPublic | null
  default_company_id?: string | null
  onboarding_should_show?: boolean
}

export type TokenResponse = AuthResponse

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

// "Remember me" storage: checked keeps tokens in localStorage so the
// device stays signed in across browser restarts (server caps the
// refresh session at 30 days); unchecked keeps them in sessionStorage
// only, so closing the browser ends the session (server cap 12 hours).
// The server enforces both durations; storage choice is the client
// half of the same decision. Never store tokens in both places.
const ACCESS_KEY = 'access_token'
const REFRESH_KEY = 'refresh_token'

function safeStorage(kind: 'local' | 'session'): Storage | null {
  try {
    return kind === 'local' ? localStorage : sessionStorage
  } catch {
    return null
  }
}

export function storeTokens(data: AuthResponse, rememberMe: boolean): void {
  const keep = safeStorage(rememberMe ? 'local' : 'session')
  const drop = safeStorage(rememberMe ? 'session' : 'local')
  drop?.removeItem(ACCESS_KEY)
  drop?.removeItem(REFRESH_KEY)
  keep?.setItem(ACCESS_KEY, data.access_token)
  if (data.refresh_token) keep?.setItem(REFRESH_KEY, data.refresh_token)
}

export function getAccessToken(): string | null {
  return (
    safeStorage('session')?.getItem(ACCESS_KEY) ??
    safeStorage('local')?.getItem(ACCESS_KEY) ??
    null
  )
}

export function getRefreshToken(): string | null {
  return (
    safeStorage('session')?.getItem(REFRESH_KEY) ??
    safeStorage('local')?.getItem(REFRESH_KEY) ??
    null
  )
}

/** True when the current session is the persistent (remember-me) kind. */
export function isRememberedSession(): boolean {
  return safeStorage('local')?.getItem(REFRESH_KEY) != null
}

export function clearTokens(): void {
  for (const kind of ['local', 'session'] as const) {
    safeStorage(kind)?.removeItem(ACCESS_KEY)
    safeStorage(kind)?.removeItem(REFRESH_KEY)
  }
}

/** Access-token expiry (ms epoch) decoded from the JWT, or null. */
export function accessTokenExpiresAt(): number | null {
  const token = getAccessToken()
  if (!token) return null
  try {
    const payload = JSON.parse(
      atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')),
    )
    return typeof payload.exp === 'number' ? payload.exp * 1000 : null
  } catch {
    return null
  }
}

let refreshInFlight: Promise<boolean> | null = null

/**
 * Rotate the refresh token once (concurrent callers share the flight,
 * so rotation-reuse theft detection is never tripped by our own UI).
 * New tokens land in the same storage the old refresh token lived in.
 * Returns false when there is no usable refresh token.
 */
export function refreshSession(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight
  const refreshToken = getRefreshToken()
  if (!refreshToken) return Promise.resolve(false)
  const rememberMe = isRememberedSession()
  refreshInFlight = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
        // A hung refresh must not wedge every request queued behind
        // it (pages stuck on all devices). 15s is generous on LAN.
        signal: AbortSignal.timeout(15000),
      })
      if (!response.ok) {
        // Only an actual rejection of the refresh token ends the
        // session. A transient failure (offline, 429, 5xx) must not
        // destroy a remembered login: reloading while the server is
        // briefly unreachable used to log the owner out for good.
        if ([400, 401, 403].includes(response.status)) clearTokens()
        return false
      }
      const data: AuthResponse = await response.json()
      // Server echoes the stored choice; trust it over local guesswork.
      storeTokens(data, data.remember_me ?? rememberMe)
      return true
    } catch {
      return false
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

function storedDeviceName(): string | null {
  try {
    return localStorage.getItem('nexus-device-name')?.trim() || null
  } catch {
    return null
  }
}

export async function login(
  email: string,
  password: string,
  rememberMe = true,
): Promise<AuthResponse> {
  const params = new URLSearchParams()
  params.append('username', email)
  params.append('password', password)
  params.append('remember_me', String(rememberMe))
  const deviceName = storedDeviceName()
  if (deviceName) params.append('device_name', deviceName)

  const response = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded',
      Accept: 'application/json',
    },
    body: params.toString(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error?.error?.message || error.detail || 'Login failed')
  }

  const data: AuthResponse = await response.json()
  storeTokens(data, data.remember_me ?? rememberMe)
  return data
}

export async function register(
  email: string,
  password: string,
  rememberMe = true,
): Promise<AuthResponse> {
  const response = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ email, password, remember_me: rememberMe, device_name: storedDeviceName() }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error?.error?.message || error.detail || 'Registration failed')
  }

  const data: AuthResponse = await response.json()
  storeTokens(data, data.remember_me ?? rememberMe)
  return data
}

export async function getCurrentUser(): Promise<UserPublic> {
  // Access tokens live 30 minutes; a remembered (or still-open
  // session-only) device refreshes silently instead of bouncing the
  // owner back to the login screen on every reopen.
  if (!getAccessToken() && getRefreshToken()) await refreshSession()
  let token = getAccessToken()
  if (!token) {
    throw Object.assign(new Error('Not authenticated'), { status: 401 })
  }

  let response = await fetch(`${API_BASE}/auth/me`, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: 'application/json',
    },
  })

  if (response.status === 401 && getRefreshToken() && (await refreshSession())) {
    token = getAccessToken()
    response = await fetch(`${API_BASE}/auth/me`, {
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/json',
      },
    })
  }

  if (!response.ok) {
    // Carry the status so callers can tell "session rejected" (401,
    // clear tokens) from "server unreachable / busy" (keep tokens).
    throw Object.assign(new Error('Failed to get current user'), {
      status: response.status,
    })
  }

  return response.json()
}

/** Persist Getting Started progress for this account (server truth). */
export async function updateOnboarding(body: {
  status?: string
  step?: number
  used_before?: boolean
}): Promise<OnboardingPublic> {
  const r = await apiFetch('/auth/me/onboarding', {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
  return r.json()
}

/**
 * Sign out: revoke the refresh session server-side (POST
 * /auth/logout) so a copied refresh token dies with the sign-out,
 * and always clear the local session — even offline or when the
 * server errors. Local tokens are dropped first so the UI is
 * signed out immediately; the revocation call carries the captured
 * tokens and is best-effort with a short timeout.
 */
export async function logout(): Promise<void> {
  const accessToken = getAccessToken()
  const refreshToken = getRefreshToken()
  clearTokens()
  if (!accessToken && !refreshToken) return
  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        ...(refreshToken ? { 'Content-Type': 'application/json' } : {}),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      // RefreshRequest requires the field when a body is present;
      // with only an access token, send no body and let the sid
      // claim identify the session.
      ...(refreshToken
        ? { body: JSON.stringify({ refresh_token: refreshToken }) }
        : {}),
      signal: AbortSignal.timeout(5000),
    })
  } catch {
    // Offline / server unreachable: the local session is already
    // cleared; the server session expires on its own cap.
  }
}

export async function apiFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const doFetch = () => {
    const token = getAccessToken()
    const headers: Record<string, string> = {
      // FormData (backup import) must keep the browser-generated
      // multipart Content-Type with its boundary; forcing JSON here
      // made the server see no file at all ("file: Field required").
      ...(options.body instanceof FormData
        ? {}
        : { 'Content-Type': 'application/json' }),
      Accept: 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...((options.headers as Record<string, string>) || {}),
    }
    return fetch(`${API_BASE}${path}`, { ...options, headers })
  }
  let response = await doFetch()
  // One silent refresh + retry on 401: the rejected request was never
  // executed server-side, so replaying it after rotation is safe.
  // FormData bodies are single-use streams in some browsers; skip
  // those (backup import) rather than replaying a consumed body.
  if (
    response.status === 401 &&
    !(options.body instanceof FormData) &&
    getRefreshToken() &&
    (await refreshSession())
  ) {
    response = await doFetch()
  }
  if (response.status === 401) {
    // Refresh already failed or was absent: the session is over.
    // App listens and returns to the login screen instead of leaving
    // a logged-in-looking shell banner-ing 401s (sweep 17:54).
    window.dispatchEvent(new CustomEvent('nexus-session-expired'))
  }
  if (!response.ok) {
    let msg = `Request failed ${response.status}`
    try {
      const e = await response.json()
      msg = e?.error?.message || e?.detail || msg
    } catch {
      /* ignore */
    }
    throw Object.assign(new Error(msg), { status: response.status })
  }
  return response
}

/**
 * Raw-fetch counterpart of apiFetch for the API modules that parse
 * their own error bodies (mega hunt 2026-12-31, cycle 6): they used
 * plain fetch, so when the 30-minute access token expired mid-session
 * every company/task/employee/… action failed with a raw
 * "Not authenticated" banner — and friendlyError then logged the user
 * out — even though the refresh token was still valid and apiFetch
 * sections refreshed silently. One silent refresh + retry with the
 * new Authorization header; a second 401 means the session is over.
 * Returns the Response untouched otherwise (callers keep their own
 * error parsing). FormData bodies are not replayed.
 */
export async function authFetch(
  url: string,
  options: RequestInit = {},
): Promise<Response> {
  let response = await fetch(url, options)
  if (
    response.status === 401 &&
    !(options.body instanceof FormData) &&
    getRefreshToken() &&
    (await refreshSession())
  ) {
    const token = getAccessToken()
    response = await fetch(url, {
      ...options,
      headers: {
        ...((options.headers as Record<string, string>) || {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    })
  }
  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent('nexus-session-expired'))
  }
  return response
}
