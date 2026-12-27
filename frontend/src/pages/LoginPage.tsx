import { useState } from 'react'
import { LoginForm } from '../components/LoginForm'
import { RegisterForm } from '../components/RegisterForm'
import { t, getLocale, getDirection } from '../i18n'
import { LanguageSwitcher } from '../i18n/LanguageSwitcher'
import { ThemeToggle } from '../components/ThemeToggle'
import { useViewportProfile } from '../shared/viewport'

import type { AuthResponse } from '../api/auth'

interface LoginPageProps {
  onLogin: (data?: AuthResponse) => void
}

export function LoginPage({ onLogin }: LoginPageProps) {
  const [showRegister, setShowRegister] = useState(false)
  const viewportProfile = useViewportProfile()

  return (
    <div className="page page-center" data-viewport={viewportProfile} lang={getLocale()} dir={getDirection()}>
      {/* Opposite empty-side top corner from the form (inline-start:
          brand side), never stuck to the form card. */}
      <div className="login-panel-tools"><LanguageSwitcher /><ThemeToggle /></div>
      <div className="login-layout">
        <div className="login-brand">
          <div className="brand-mark" aria-hidden="true">N</div>
          <h1 className="login-brand-title">{t("نيكسوس آي")}</h1>
          <p className="login-brand-tagline">{t("شركاتك الافتراضية وموظفوك، على جهازك")}</p>
          <ul className="login-features">
            <li>
              <span className="feature-icon" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                </svg>
              </span>
              <span>{t("بياناتك تبقى عندك")}</span>
            </li>
            <li>
              <span className="feature-icon" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
                  <circle cx="9" cy="7" r="4" />
                  <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
                </svg>
              </span>
              <span>{t("الموظفون")}</span>
            </li>
            <li>
              <span className="feature-icon" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
              </span>
              <span>{t("المحادثات")}</span>
            </li>
          </ul>
        </div>

        <div className="login-form-panel">
          <div className="card">
            <h2 className="card-title">{showRegister ? t("إنشاء حساب جديد") : t("تسجيل الدخول")}</h2>

            <div key={showRegister ? 'register' : 'login'} className="auth-switch">
            {!showRegister ? (
              <>
                <LoginForm onLoginSuccess={(data) => onLogin(data)} />
                <div className="page-footer">
                  <span>{t("ليس لديك حساب؟")} </span>
                  <button type="button" className="link-button" onClick={() => setShowRegister(true)}>
                    {t("التسجيل")}
                  </button>
                </div>
              </>
            ) : (
              <>
                <RegisterForm onRegisterSuccess={(data) => onLogin(data)} />
                <div className="page-footer">
                  <span>{t("لديك حساب بالفعل؟")} </span>
                  <button type="button" className="link-button" onClick={() => setShowRegister(false)}>
                    {t("تسجيل الدخول")}
                  </button>
                </div>
              </>
            )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}