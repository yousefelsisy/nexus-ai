import { useState } from 'react'
import { PasswordInput } from './PasswordInput'
import { friendlyError } from '../shared/errors'
import { login, type AuthResponse } from '../api/auth'
import { RememberMeField } from './RememberMeField'
import { t } from '../i18n'

interface LoginFormProps {
  onLoginSuccess: (data: AuthResponse) => void
}

export function LoginForm({ onLoginSuccess }: LoginFormProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [rememberMe, setRememberMe] = useState(true)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)

    let failed = false
    try {
      onLoginSuccess(await login(email, password, rememberMe))
    } catch (err) {
      failed = true
      setError(friendlyError(err, t("فشل تسجيل الدخول")))
    } finally {
      setLoading(false)
      // Sweep 2026-12-31 05:54: inputs are disabled while loading, so
      // the focused password field lost focus to <body> on a wrong
      // password. Land back on it (selected) so retrying is one type.
      if (failed) requestAnimationFrame(() => {
        const pw = document.getElementById('password') as HTMLInputElement | null
        pw?.focus(); pw?.select()
      })
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <div className="form-group">
        <label htmlFor="email">{t("البريد الإلكتروني")}</label>
        <input
          type="email"
          id="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="example@email.com"
          required
          disabled={loading}
        />
      </div>

      <div className="form-group">
        <label htmlFor="password">{t("كلمة المرور")}</label>
        <PasswordInput
          id="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="••••••••"
          required
          disabled={loading}
        />
      </div>

      <RememberMeField id="remember-me-login" checked={rememberMe} disabled={loading} onChange={setRememberMe} />

      {error && <div className="error-message small" role="alert">{error}</div>}

      <button type="submit" className="btn btn-primary" disabled={loading}>
        {loading ? t("جاري التسجيل...") : t("تسجيل الدخول")}
      </button>
    </form>
  )
}