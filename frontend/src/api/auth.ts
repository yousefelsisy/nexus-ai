export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface UserPublic {
  id: string
  email: string
  is_active: boolean
  is_admin: boolean
  created_at: string
  updated_at: string
}

export interface AuthResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export async function login(email: string, password: string): Promise<AuthResponse> {
  const params = new URLSearchParams()
  params.append('username', email)
  params.append('password', password)

  const response = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded',
      'Accept': 'application/json',
    },
    body: params.toString(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error?.error?.message || error.detail || 'Login failed')
  }

  const data: AuthResponse = await response.json()
  localStorage.setItem('access_token', data.access_token)
  return data
}

export async function register(email: string, password: string): Promise<AuthResponse> {
  const response = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    },
    body: JSON.stringify({ email, password }),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error?.error?.message || error.detail || 'Registration failed')
  }

  const data: AuthResponse = await response.json()
  localStorage.setItem('access_token', data.access_token)
  return data
}

export async function getCurrentUser(): Promise<UserPublic> {
  const token = localStorage.getItem('access_token')
  if (!token) throw new Error('Not authenticated')

  const response = await fetch(`${API_BASE}/auth/me`, {
    headers: {
      'Authorization': `Bearer ${token}`,
      'Accept': 'application/json',
    },
  })

  if (!response.ok) {
    throw new Error('Failed to get current user')
  }

  return response.json()
}

export function logout(): void {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
}

export function getAccessToken(): string | null {
  return localStorage.getItem('access_token')
}
export async function apiFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const token = localStorage.getItem('access_token')
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
    ...((options.headers as Record<string, string>) || {}),
  }
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  if (!response.ok) {
    let msg = `Request failed ${response.status}`
    try { const e = await response.json(); msg = e?.error?.message || e?.detail || msg } catch { /* ignore */ }
    throw Object.assign(new Error(msg), { status: response.status })
  }
  return response
}
