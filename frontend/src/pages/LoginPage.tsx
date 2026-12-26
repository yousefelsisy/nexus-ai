import { useState } from 'react'
import { LoginForm } from '../components/LoginForm'
import { RegisterForm } from '../components/RegisterForm'
import { t, getLocale, getDirection } from '../i18n'
import { LanguageSwitcher } from '../i18n/LanguageSwitcher'
import { ThemeToggle } from '../components/ThemeToggle'

interface LoginPageProps {
  onLogin: () => void
}

export function LoginPage({ onLogin }: LoginPageProps) {
  const [showRegister, setShowRegister] = useState(false)

  return (
    <div className="page page-center" lang={getLocale()} dir={getDirection()}>
      <div className="login-layout">
        <div className="login-brand">
          <div className="brand-mark" aria-hidden="true">
            <svg width="30" height="30" viewBox="0 0 26 26" fill="none">
              <path d="M5 21V5l16 16V5" stroke="#22d3ee" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"/>
              <circle cx="5" cy="21" r="2.4" fill="#e9a13b"/><circle cx="21" cy="5" r="2.4" fill="#e9a13b"/>
            </svg>
          </div>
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
          <div className="login-panel-tools"><ThemeToggle /><LanguageSwitcher /></div>
          <div className="card">
            <h2 className="card-title">{showRegister ? t("إنشاء حساب جديد") : t("تسجيل الدخول")}</h2>

            <div key={showRegister ? 'register' : 'login'} className="auth-switch">
            {!showRegister ? (
              <>
                <LoginForm onLoginSuccess={() => onLogin()} />
                <div className="page-footer">
                  <span>{t("ليس لديك حساب؟")} </span>
                  <button type="button" className="link-button" onClick={() => setShowRegister(true)}>
                    {t("التسجيل")}
                  </button>
                </div>
              </>
            ) : (
              <>
                <RegisterForm onRegisterSuccess={() => onLogin()} />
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