import { useState } from 'react'
import { friendlyError } from '../shared/errors'
import { login } from '../api/auth'
import { t } from '../i18n'

interface LoginFormProps {
  onLoginSuccess: () => void
}

export function LoginForm({ onLoginSuccess }: LoginFormProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)

    try {
      await login(email, password)
      onLoginSuccess()
    } catch (err) {
      setError(friendlyError(err, t("فشل تسجيل الدخول")))
    } finally {
      setLoading(false)
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <div className="form-group">
        <label htmlFor="email">{t("البريد الإلكتروني")}</label>
        <input
          type="email"
          id="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="example@email.com"
          required
          disabled={loading}
        />
      </div>

      <div className="form-group">
        <label htmlFor="password">{t("كلمة المرور")}</label>
        <input
          type="password"
          id="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="••••••••"
          required
          disabled={loading}
        />
      </div>

      {error && <div className="error-message small">{error}</div>}

      <button type="submit" className="btn btn-primary" disabled={loading}>
        {loading ? t("جاري التسجيل...") : t("تسجيل الدخول")}
      </button>
    </form>
  )
}