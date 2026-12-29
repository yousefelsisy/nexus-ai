import { useState } from 'react'
import { PasswordInput } from './PasswordInput'
import { friendlyError } from '../shared/errors'
import { register, type AuthResponse } from '../api/auth'
import { RememberMeField } from './RememberMeField'
import { t } from '../i18n'

interface RegisterFormProps {
  onRegisterSuccess: (data: AuthResponse) => void
}

export function RegisterForm({ onRegisterSuccess }: RegisterFormProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [rememberMe, setRememberMe] = useState(true)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) { setError(t("أدخل بريدًا إلكترونيًا صحيحًا")); return }
    if (password.length < 8) { setError(t("كلمة المرور قصيرة جدًا (8 أحرف على الأقل)")); return }
    if (password !== confirmPassword) {
      setError(t("كلمتا المرور غير متطابقتان"))
      return
    }

    setLoading(true)

    try {
      onRegisterSuccess(await register(email, password, rememberMe))
    } catch (err) {
      setError(friendlyError(err, t("فشل التسجيل")))
    } finally {
      setLoading(false)
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      <div className="form-group">
        <label htmlFor="email-register">{t("البريد الإلكتروني")}</label>
        <input
          type="email"
          id="email-register"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="example@email.com"
          required
          disabled={loading}
        />
      </div>

      <div className="form-group">
        <label htmlFor="password-register">{t("كلمة المرور")}</label>
        <PasswordInput
          id="password-register"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="••••••••"
          required
          disabled={loading}
        />
      </div>

      <div className="form-group">
        <label htmlFor="confirm-password">{t("تأكيد كلمة المرور")}</label>
        <PasswordInput
          id="confirm-password"
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
          placeholder="••••••••"
          required
          disabled={loading}
        />
      </div>

      <RememberMeField id="remember-me-register" checked={rememberMe} disabled={loading} onChange={setRememberMe} />

      {error && <div className="error-message small">{error}</div>}

      <button type="submit" className="btn btn-primary" disabled={loading}>
        {loading ? t("جاري التسجيل...") : t("إنشاء حساب")}
      </button>
    </form>
  )
}