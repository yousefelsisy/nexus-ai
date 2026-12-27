import { useEffect, useRef, useState } from 'react'
import { PasswordInput } from './PasswordInput'
import { LANGUAGES, getDirection, getLocale, setLocale, t } from '../i18n'
import { createCompany } from '../api/companies'
import { createProvider } from '../api/providers'
import { createEmployee } from '../api/employees'
import { getLanStatus, startLan, stopLan } from '../api/lan'
import { backupBeforeUpdate, exportBackup } from '../api/updates'
import { friendlyError } from '../shared/errors'
import {
  WIZARD_STEP_COUNT,
  WizardProgress,
  defaultWizardProgress,
  loadWizardProgress,
  saveWizardProgress,
} from './gettingStartedState'

interface GettingStartedWizardProps {
  /** Account the progress belongs to (per-user storage key). */
  userId?: string | null
  /** Jump straight to a step (deep link / reopen); progress is kept. */
  initialStep?: number
  onClose: (result: 'completed' | 'skipped', companyId: string | null) => void
}

const STEP_LABELS = [
  { label: "اللغة" },
  { label: "المظهر" },
  { label: "شركتك الأولى" },
  { label: "مزود الذكاء الاصطناعي (اختياري)" },
  { label: "المدير التنفيذي أو أول موظف" },
  { label: "الشبكة المحلية" },
  { label: "النسخ الاحتياطي والتصدير" },
]

function storedTheme(): 'light' | 'dark' {
  try {
    return localStorage.getItem('nexus-theme') === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

function applyTheme(theme: 'light' | 'dark') {
  document.documentElement.dataset.theme = theme
  try {
    localStorage.setItem('nexus-theme', theme)
  } catch {
    /* storage unavailable */
  }
}

/**
 * First-open Getting Started wizard: language, theme, company,
 * optional AI provider, CEO/first employee, local-network access and
 * a backup reminder. Every step is skippable, progress persists
 * locally (resumable, reopenable from the sidebar), and each step
 * applies through the same APIs the main UI uses.
 */
export function GettingStartedWizard({ userId, initialStep, onClose }: GettingStartedWizardProps) {
  const [progress, setProgress] = useState<WizardProgress>(() => {
    const saved = loadWizardProgress(userId) ?? defaultWizardProgress(getLocale(), storedTheme())
    return {
      ...saved,
      status: 'in-progress',
      step:
        initialStep !== undefined
          ? Math.min(WIZARD_STEP_COUNT - 1, Math.max(0, initialStep))
          : saved.step,
      language: saved.language || getLocale(),
      theme: storedTheme(),
    }
  })
  const [providerSecret, setProviderSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [lanRunning, setLanRunning] = useState<boolean | null>(null)
  const finishedRef = useRef(false)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const lanTouchedRef = useRef(false)

  const step = progress.step
  const isLast = step === WIZARD_STEP_COUNT - 1

  // Persist every change so closing/reloading mid-wizard resumes here.
  useEffect(() => {
    if (!finishedRef.current) saveWizardProgress(progress, userId)
  }, [progress, userId])

  useEffect(() => {
    headingRef.current?.focus()
    setError(null)
    setNotice(null)
  }, [step])

  // Reflect the real LAN state when that step opens (unless the user
  // already changed the toggle/port in this wizard run).
  useEffect(() => {
    if (step !== 5 || lanTouchedRef.current) return
    let cancelled = false
    getLanStatus()
      .then((status) => {
        if (cancelled) return
        setLanRunning(status.running)
        setProgress((p) => ({
          ...p,
          lanEnabled: status.running,
          lanPort: status.port ?? p.lanPort,
        }))
      })
      .catch(() => {
        if (!cancelled) setLanRunning(null)
      })
    return () => {
      cancelled = true
    }
  }, [step])

  const patch = (values: Partial<WizardProgress>) =>
    setProgress((p) => ({ ...p, ...values }))

  const goTo = (next: number) =>
    patch({ step: Math.min(WIZARD_STEP_COUNT - 1, Math.max(0, next)) })

  const close = (result: 'completed' | 'skipped') => {
    finishedRef.current = true
    saveWizardProgress({ ...progress, status: result }, userId)
    onClose(result, progress.companyId)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) close('skipped')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, progress])

  const fail = (err: unknown) =>
    setError(friendlyError(err, t("حدث خطأ، حاول مرة أخرى أو تخطَّ هذه الخطوة.")))

  const handleContinue = async () => {
    if (busy) return
    setError(null)
    setNotice(null)
    try {
      if (step === 0) {
        if (progress.language !== getLocale()) {
          // Persist the next step first: setLocale reloads the page,
          // and the wizard resumes on the theme step in the new
          // language instead of restarting.
          saveWizardProgress({ ...progress, step: 1, status: 'in-progress' }, userId)
          setLocale(progress.language)
          return
        }
        goTo(1)
        return
      }
      if (step === 1) {
        applyTheme(progress.theme)
        goTo(2)
        return
      }
      setBusy(true)
      if (step === 2 && !progress.companyId) {
        if (!progress.companyName.trim()) {
          setError(t("أكمل الحقول المطلوبة أو تخطَّ هذه الخطوة."))
          return
        }
        const company = await createCompany(
          progress.companyName.trim(),
          progress.companyDescription.trim(),
        )
        patch({ companyId: company.id, step: 3 })
        try {
          localStorage.setItem('selectedCompany', JSON.stringify(company.id))
        } catch {
          /* storage unavailable */
        }
        return
      }
      if (step === 3 && !progress.providerId) {
        const name = progress.providerName.trim()
        const baseUrl = progress.providerBaseUrl.trim()
        if (name || baseUrl || providerSecret) {
          if (!name || !baseUrl) {
            setError(t("أكمل الحقول المطلوبة أو تخطَّ هذه الخطوة."))
            return
          }
          const provider = await createProvider(name, baseUrl, providerSecret)
          setProviderSecret('')
          patch({ providerId: provider.id, step: 4 })
          return
        }
        // Empty optional step: Continue simply moves on.
        goTo(4)
        return
      }
      if (step === 4 && !progress.employeeId) {
        if (!progress.companyId) {
          setError(t("أنشئ شركة أولًا لإضافة موظف، أو تخطَّ هذه الخطوة."))
          return
        }
        if (!progress.employeeName.trim()) {
          setError(t("أكمل الحقول المطلوبة أو تخطَّ هذه الخطوة."))
          return
        }
        const employee = await createEmployee(progress.companyId, {
          name: progress.employeeName.trim(),
          role: progress.employeeRole.trim() || t("الرئيس التنفيذي"),
          system_prompt: null,
          provider_connection_id: progress.providerId,
          provider_model_id: null,
          department_id: null,
          rank: 'ceo',
          manager_id: null,
          memory_scopes: ['company', 'employee'],
          task_scope: 'company',
          assigner_id: null,
          can_edit_office: true,
          can_hire: true,
          can_create_department: true,
          can_fire: true,
          can_manage_tasks: true,
          can_manage_memory: true,
        })
        patch({ employeeId: employee.id, step: 5 })
        return
      }
      if (step === 5) {
        if (progress.lanEnabled) {
          if (
            !Number.isInteger(progress.lanPort) ||
            progress.lanPort < 1024 ||
            progress.lanPort > 65535
          ) {
            setError(t("يجب أن يكون المنفذ بين 1024 و65535."))
            return
          }
          const status = await startLan(progress.lanPort)
          setLanRunning(status.running)
          patch({ lanPort: status.port ?? progress.lanPort, step: 6 })
        } else {
          if (lanRunning) {
            const status = await stopLan()
            setLanRunning(status.running)
          }
          goTo(6)
        }
        return
      }
      if (isLast) {
        close('completed')
        return
      }
      goTo(step + 1)
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  const handleBackup = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await backupBeforeUpdate()
      setNotice(t("تم إنشاء النسخة الاحتياطية"))
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await exportBackup()
      setNotice(t("تم تصدير النسخة الاحتياطية"))
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="wizard-overlay" lang={getLocale()} dir={getDirection()}>
      <div
        className="wizard-card card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="wizard-title"
      >
        <div className="wizard-header">
          <div className="wizard-heading">
            <p className="wizard-eyebrow">{t("البدء")}</p>
            <h2 id="wizard-title" ref={headingRef} tabIndex={-1}>
              {t("مرحبًا بك في NEXUS AI")}
            </h2>
            <p className="wizard-subtitle">
              {t("لنجهّز برنامجك في خطوات قصيرة. يمكنك تخطي أي خطوة والعودة لاحقًا.")}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-ghost wizard-close"
            onClick={() => close('skipped')}
            disabled={busy}
            aria-label={t("تخطي الإعداد")}
          >
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M5 5l14 14M19 5L5 19" />
            </svg>
          </button>
        </div>

        <div className="wizard-progress">
          <div
            className="wizard-progress-bar"
            role="progressbar"
            aria-valuemin={1}
            aria-valuemax={WIZARD_STEP_COUNT}
            aria-valuenow={step + 1}
            aria-label={t("الخطوة {0} من {1}", { 0: step + 1, 1: WIZARD_STEP_COUNT })}
          >
            <span style={{ width: `${((step + 1) / WIZARD_STEP_COUNT) * 100}%` }} />
          </div>
          <p className="wizard-step-count">
            {t("الخطوة {0} من {1}", { 0: step + 1, 1: WIZARD_STEP_COUNT })}
            {' · '}
            {t(STEP_LABELS[step].label)}
          </p>
          <ol className="wizard-steps">
            {STEP_LABELS.map((item, index) => (
              <li key={item.label}>
                <button
                  type="button"
                  className={`wizard-step-chip ${index === step ? 'active' : ''} ${index < step ? 'done' : ''}`}
                  onClick={() => goTo(index)}
                  disabled={busy}
                  aria-current={index === step ? 'step' : undefined}
                >
                  {index + 1}. {t(item.label)}
                </button>
              </li>
            ))}
          </ol>
        </div>

        <div className="wizard-body">
          {step === 0 && (
            <div className="form">
              <h3>{t("اختر لغتك")}</h3>
              <div className="form-group">
                <label htmlFor="wizard-language">{t("اللغة")}</label>
                <select
                  id="wizard-language"
                  value={progress.language}
                  onChange={(e) => patch({ language: e.target.value })}
                  disabled={busy}
                >
                  {LANGUAGES.map((language) => (
                    <option key={language.code} value={language.code}>
                      {language.nativeName} ({language.code})
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="form">
              <h3>{t("اختر المظهر")}</h3>
              <div className="wizard-choice-row" role="radiogroup" aria-label={t("المظهر")}>
                {(
                  [
                    { value: 'light', label: "فاتح" },
                    { value: 'dark', label: "داكن" },
                  ] as const
                ).map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    role="radio"
                    aria-checked={progress.theme === option.value}
                    className={`wizard-choice wizard-choice-${option.value} ${progress.theme === option.value ? 'selected' : ''}`}
                    onClick={() => {
                      patch({ theme: option.value })
                      applyTheme(option.value)
                    }}
                    disabled={busy}
                  >
                    <span className="wizard-choice-preview" aria-hidden="true" />
                    <span>{t(option.label)}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="form">
              <h3>{t("أنشئ شركتك")}</h3>
              <p className="wizard-hint">
                {t("أنشئ شركتك الأولى، أو تخطَّ هذه الخطوة وأنشئها لاحقًا.")}
              </p>
              {progress.companyId ? (
                <p className="wizard-done" role="status">
                  {t("تم")}: {progress.companyName}
                </p>
              ) : (
                <>
                  <div className="form-group">
                    <label htmlFor="wizard-company-name">{t("اسم الشركة")}</label>
                    <input
                      id="wizard-company-name"
                      type="text"
                      value={progress.companyName}
                      onChange={(e) => patch({ companyName: e.target.value })}
                      disabled={busy}
                      autoComplete="organization"
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="wizard-company-description">{t("الوصف")}</label>
                    <textarea
                      id="wizard-company-description"
                      value={progress.companyDescription}
                      onChange={(e) => patch({ companyDescription: e.target.value })}
                      disabled={busy}
                      rows={3}
                    />
                  </div>
                </>
              )}
            </div>
          )}

          {step === 3 && (
            <div className="form">
              <h3>{t("مزود الذكاء الاصطناعي (اختياري)")}</h3>
              <p className="wizard-hint">
                {t("يمكنك إضافة مزود لاحقًا. لا تحتاج إلى مفتاح حقيقي لاستكشاف البرنامج.")}
              </p>
              {progress.providerId ? (
                <p className="wizard-done" role="status">
                  {t("تم")}: {progress.providerName}
                </p>
              ) : (
                <>
                  <div className="form-group">
                    <label htmlFor="wizard-provider-name">{t("اسم المزود")}</label>
                    <input
                      id="wizard-provider-name"
                      type="text"
                      value={progress.providerName}
                      onChange={(e) => patch({ providerName: e.target.value })}
                      disabled={busy}
                      placeholder="OpenAI"
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="wizard-provider-url">{t("URL الأساسي")}</label>
                    <input
                      id="wizard-provider-url"
                      type="url"
                      dir="ltr"
                      value={progress.providerBaseUrl}
                      onChange={(e) => patch({ providerBaseUrl: e.target.value })}
                      disabled={busy}
                      placeholder="https://api.openai.com/v1"
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="wizard-provider-secret">
                      {t("سر/مفتاح (اختياري، يُحفظ مشفرًا)")}
                    </label>
                    <PasswordInput
                      id="wizard-provider-secret"
                      dir="ltr"
                      value={providerSecret}
                      onChange={(e) => setProviderSecret(e.target.value)}
                      disabled={busy}
                      autoComplete="off"
                    />
                  </div>
                </>
              )}
            </div>
          )}

          {step === 4 && (
            <div className="form">
              <h3>{t("المدير التنفيذي أو أول موظف")}</h3>
              <p className="wizard-hint">
                {t("أضف المدير التنفيذي لشركتك، أو تخطَّ هذه الخطوة.")}
              </p>
              {progress.employeeId ? (
                <p className="wizard-done" role="status">
                  {t("تم")}: {progress.employeeName}
                </p>
              ) : !progress.companyId ? (
                <p className="wizard-hint" role="status">
                  {t("أنشئ شركة أولًا لإضافة موظف، أو تخطَّ هذه الخطوة.")}
                </p>
              ) : (
                <>
                  <div className="form-group">
                    <label htmlFor="wizard-employee-name">{t("اسم الموظف")}</label>
                    <input
                      id="wizard-employee-name"
                      type="text"
                      value={progress.employeeName}
                      onChange={(e) => patch({ employeeName: e.target.value })}
                      disabled={busy}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="wizard-employee-role">{t("الدور")}</label>
                    <input
                      id="wizard-employee-role"
                      type="text"
                      value={progress.employeeRole}
                      onChange={(e) => patch({ employeeRole: e.target.value })}
                      disabled={busy}
                      placeholder={t("الرئيس التنفيذي")}
                    />
                  </div>
                </>
              )}
            </div>
          )}

          {step === 5 && (
            <div className="form">
              <h3>{t("الشبكة المحلية")}</h3>
              <p className="wizard-hint">
                {t("اسمح لأجهزة شبكتك المنزلية بالوصول إلى البرنامج. لا تعرضه للإنترنت أبدًا.")}
              </p>
              <div className="remember-me">
                <label className="remember-me-label" htmlFor="wizard-lan-enabled">
                  <input
                    type="checkbox"
                    id="wizard-lan-enabled"
                    checked={progress.lanEnabled}
                    disabled={busy}
                    onChange={(e) => {
                      lanTouchedRef.current = true
                      patch({ lanEnabled: e.target.checked })
                    }}
                  />
                  <span>{t("تشغيل الشبكة المحلية")}</span>
                </label>
              </div>
              <div className="form-group">
                <label htmlFor="wizard-lan-port">{t("المنفذ (Port)")}</label>
                <input
                  id="wizard-lan-port"
                  type="number"
                  dir="ltr"
                  min={1024}
                  max={65535}
                  value={progress.lanPort || ''}
                  disabled={busy || !progress.lanEnabled}
                  onChange={(e) => {
                    lanTouchedRef.current = true
                    patch({ lanPort: Number(e.target.value) })
                  }}
                />
              </div>
            </div>
          )}

          {step === 6 && (
            <div className="form">
              <h3>{t("النسخ الاحتياطي والتصدير")}</h3>
              <p className="wizard-hint">
                {t("أنشئ نسخة احتياطية الآن واحتفظ بها في مكان آمن. يمكنك التصدير لاحقًا من التحديثات والنسخ الاحتياطي.")}
              </p>
              <div className="wizard-action-row">
                <button type="button" className="btn btn-secondary" onClick={handleBackup} disabled={busy}>
                  {t("إنشاء نسخة احتياطية")}
                </button>
                <button type="button" className="btn btn-secondary" onClick={handleExport} disabled={busy}>
                  {t("تصدير نسخة احتياطية")}
                </button>
              </div>
            </div>
          )}

          {notice && (
            <div className="wizard-notice" role="status">
              {notice}
            </div>
          )}
          {error && (
            <div className="error-message" role="alert">
              {error}
            </div>
          )}
        </div>

        <div className="wizard-footer">
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => close('skipped')}
            disabled={busy}
          >
            {t("تخطي الإعداد")}
          </button>
          <div className="wizard-footer-actions">
            {step > 0 && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => goTo(step - 1)}
                disabled={busy}
              >
                {t("السابق")}
              </button>
            )}
            {!isLast && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => goTo(step + 1)}
                disabled={busy}
              >
                {t("تخطي هذه الخطوة")}
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleContinue}
              disabled={busy}
            >
              {busy ? t("جاري الحفظ...") : isLast ? t("إنهاء الإعداد") : t("التالي")}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
