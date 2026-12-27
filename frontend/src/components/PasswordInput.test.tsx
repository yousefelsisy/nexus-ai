import { fireEvent, render, screen } from '@testing-library/react'
import { beforeAll, describe, expect, it } from 'vitest'
import { PasswordInput } from './PasswordInput'
import { LoginForm } from './LoginForm'
import { RegisterForm } from './RegisterForm'
import { initI18n } from '../i18n'

beforeAll(async () => {
  await initI18n('en')
})

describe('PasswordInput eye toggle', () => {
  it('toggles visibility with accessible labels and aria-pressed', () => {
    render(
      <label>
        Password
        <PasswordInput defaultValue="secret123" autoComplete="current-password" />
      </label>,
    )
    const input = screen.getByLabelText('Password')
    expect(input).toHaveAttribute('type', 'password')
    const eye = screen.getByRole('button', { name: 'Show password' })
    expect(eye).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(eye)
    expect(input).toHaveAttribute('type', 'text')
    expect(input).toHaveValue('secret123')
    const hide = screen.getByRole('button', { name: 'Hide password' })
    expect(hide).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(hide)
    expect(input).toHaveAttribute('type', 'password')
  })

  it('login and register forms each have eye toggles', () => {
    const { unmount } = render(<LoginForm onLoginSuccess={() => {}} />)
    expect(screen.getAllByRole('button', { name: 'Show password' })).toHaveLength(1)
    unmount()
    render(<RegisterForm onRegisterSuccess={() => {}} />)
    expect(screen.getAllByRole('button', { name: 'Show password' })).toHaveLength(2)
    // Each toggle controls only its own field.
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'Show password' })[0])
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'text')
    expect(screen.getByLabelText('Confirm Password')).toHaveAttribute('type', 'password')
  })
})
