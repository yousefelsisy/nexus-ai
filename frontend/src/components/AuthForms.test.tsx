import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { LoginForm } from './LoginForm'
import { RegisterForm } from './RegisterForm'
import { initI18n } from '../i18n'

const mockFetch = vi.fn()
globalThis.fetch = mockFetch

function tokenResponse(rememberMe: boolean) {
  return {
    ok: true,
    status: 200,
    json: async () => ({
      access_token: 'a',
      refresh_token: 'r',
      token_type: 'bearer',
      remember_me: rememberMe,
    }),
  }
}

beforeAll(async () => {
  await initI18n('en')
})

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  mockFetch.mockReset()
})

describe('Remember me checkbox', () => {
  it('login shows it checked by default and sends the unchecked choice', async () => {
    mockFetch.mockResolvedValueOnce(tokenResponse(false))
    const onLoginSuccess = vi.fn()
    render(<LoginForm onLoginSuccess={onLoginSuccess} />)
    const checkbox = screen.getByLabelText('Remember me')
    expect(checkbox).toBeChecked()
    expect(screen.getByText(/30 days/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Email'), {
      target: { value: 'owner@example.com' },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'password123' },
    })
    fireEvent.click(checkbox)
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(onLoginSuccess).toHaveBeenCalled())
    expect(String(mockFetch.mock.calls[0][1].body)).toContain('remember_me=false')
    expect(sessionStorage.getItem('refresh_token')).toBe('r')
    expect(localStorage.getItem('refresh_token')).toBeNull()
  })

  it('register shows it and sends the checked choice', async () => {
    mockFetch.mockResolvedValueOnce(tokenResponse(true))
    const onRegisterSuccess = vi.fn()
    render(<RegisterForm onRegisterSuccess={onRegisterSuccess} />)
    expect(screen.getByLabelText('Remember me')).toBeChecked()

    fireEvent.change(screen.getByLabelText('Email'), {
      target: { value: 'owner@example.com' },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'password123' },
    })
    fireEvent.change(screen.getByLabelText('Confirm Password'), {
      target: { value: 'password123' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    await waitFor(() => expect(onRegisterSuccess).toHaveBeenCalled())
    const body = JSON.parse(String(mockFetch.mock.calls[0][1].body))
    expect(body.remember_me).toBe(true)
    expect(localStorage.getItem('refresh_token')).toBe('r')
    expect(sessionStorage.getItem('refresh_token')).toBeNull()
  })
})

describe('Register validation messages', () => {
  it('names the email problem instead of a generic required-fields error', async () => {
    render(<RegisterForm onRegisterSuccess={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Email'), {
      target: { value: 'not-an-email' },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'password123' },
    })
    fireEvent.change(screen.getByLabelText('Confirm Password'), {
      target: { value: 'password123' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText('Enter a valid email address')).toBeInTheDocument()
    expect(mockFetch).not.toHaveBeenCalled()
  })

  // Mega hunt 2026-12-31 cycle 6: bad email + short + mismatched
  // passwords reported only the email, three round-trips to fix all.
  it('reports every register problem at once and focuses the first field', async () => {
    render(<RegisterForm onRegisterSuccess={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'nope' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } })
    fireEvent.change(screen.getByLabelText('Confirm Password'), { target: { value: 'different' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText('Enter a valid email address')).toBeInTheDocument()
    expect(screen.getByText(/too short/i)).toBeInTheDocument()
    expect(screen.getByText(/do not match/i)).toBeInTheDocument()
    expect(document.activeElement?.id).toBe('email-register')
    expect(mockFetch).not.toHaveBeenCalled()
  })
})

describe('email autocomplete (sweep 2026-12-29 17:54)', () => {
  it('login and register email fields declare autocomplete=email', () => {
    const { unmount } = render(<LoginForm onLoginSuccess={vi.fn()} />)
    expect(screen.getByLabelText('Email').getAttribute('autocomplete')).toBe('email')
    unmount()
    render(<RegisterForm onRegisterSuccess={vi.fn()} />)
    expect(screen.getByLabelText('Email').getAttribute('autocomplete')).toBe('email')
  })
})

// Sweep 2026-12-31 05:54: a wrong password dropped focus to <body>
// (inputs disabled while loading) and the error had no live region.
describe('login failure focus (sweep 2026-12-31 05:54)', () => {
  it('announces the error and returns focus to the password field', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: false, status: 401,
      json: async () => ({ detail: 'Incorrect email or password' }),
    })
    render(<LoginForm onLoginSuccess={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'owner@example.com' } })
    const pw = screen.getByLabelText('Password')
    fireEvent.change(pw, { target: { value: 'wrongpass999' } })
    pw.focus()
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Incorrect email or password')
    await waitFor(() => expect(document.activeElement?.id).toBe('password'))
  })
})
