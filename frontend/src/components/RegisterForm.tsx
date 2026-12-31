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
  const [errors, setErrors] = useState<string[]>([])
  const [loading, setLoading] = useState(false)
  const [rememberMe, setRememberMe] = useState(true)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    // Mega hunt 2026-12-31 cycle 6: validation stopped at the first
    // problem, so a bad email + short + mismatched passwords took
    // three submit round-trips to discover. Report all at once and
    // focus the first invalid field.
    const problems: Array<[string, string]> = []
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      problems.push(['email-register', t("أدخل بريدًا إلكترونيًا صحيحًا")])
    }
    if (password.length < 8) {
      problems.push(['password-register', t("كلمة المرور قصيرة جدًا (8 أحرف على الأقل)")])
    }
    if (password !== confirmPassword) {
      problems.push(['confirm-password', t("كلمتا المرور غير متطابقتان")])
    }
    if (problems.length) {
      setErrors(problems.map(([, msg]) => msg))
      document.getElementById(problems[0][0])?.focus()
      return
    }
    setErrors([])

    setLoading(true)

    let failed = false
    try {
      onRegisterSuccess(await register(email, password, rememberMe))
    } catch (err) {
      failed = true
      setErrors([friendlyError(err, t("فشل التسجيل"))])
    } finally {
      setLoading(false)
      // Same focus loss as LoginForm (sweep 2026-12-31 05:54): the
      // disabled inputs dropped focus to <body> on a server error.
      if (failed) requestAnimationFrame(() => {
        document.getElementById('email-register')?.focus()
      })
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

      {errors.length > 0 && (
        <div className="error-message small" role="alert">
          {errors.map((msg) => <div key={msg}>{msg}</div>)}
        </div>
      )}

      <button type="submit" className="btn btn-primary" disabled={loading}>
        {loading ? t("جاري التسجيل...") : t("إنشاء حساب")}
      </button>
    </form>
  )
}