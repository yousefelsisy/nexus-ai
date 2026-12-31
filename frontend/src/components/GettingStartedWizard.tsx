import { useEffect, useRef, useState } from 'react'
import { PasswordInput } from './PasswordInput'
import { LANGUAGES, getDirection, getLocale, setLocale, t } from '../i18n'
import { createCompany, listCompanies } from '../api/companies'
import { updateOnboarding, type OnboardingPublic } from '../api/auth'
import { createProvider } from '../api/providers'
import { createEmployee } from '../api/employees'
import { getLanStatus, startLan, stopLan } from '../api/lan'
import { exportBackup, importBackup, listLocalBackups, restoreLocalBackup, type LocalBackup } from '../api/updates'
import { applyTheme as applyAppTheme, storedTheme } from '../shared/theme'
import { friendlyError } from '../shared/errors'
import { writeSelectedCompany } from '../shared/selectedCompany'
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
  /**
   * Server onboarding state. The used-before/restore branch exists
   * ONLY on path="returning_choice" (first-ever account, still
   * pending); path="new" (every later account) and manual reopens
   * go straight to guided setup. Absent = guided, never returning.
   */
  onboarding?: OnboardingPublic | null
  /** Jump straight to a step (deep link / reopen); progress is kept. */
  initialStep?: number
  onClose: (result: 'completed' | 'skipped', companyId: string | null) => void
}

const GUIDED_STEP_LABELS = [
  { label: "هل استخدمت البرنامج من قبل؟" },
  { label: "اللغة" },
  { label: "المظهر" },
  { label: "شركتك الأولى" },
  { label: "مزود الذكاء الاصطناعي (اختياري)" },
  { label: "المدير التنفيذي أو أول موظف" },
  { label: "الشبكة المحلية" },
  { label: "نسخة احتياطية واحدة" },
]
const RETURNING_STEP_LABELS = [
  { label: "هل استخدمت البرنامج من قبل؟" },
  { label: "المتابعة أو الاستعادة" },
]


/**
 * Getting Started as a full page (not an overlay). First question:
 * used the program before? Returning users continue with their data
 * or restore a backup; new users get guided steps (language, theme,
 * company, optional provider, CEO, local network, one backup file).
 * Progress persists locally and every step uses the main UI APIs.
 */
export function GettingStartedWizard({ userId, onboarding, initialStep, onClose }: GettingStartedWizardProps) {
  const allowReturning = onboarding?.path === 'returning_choice' && onboarding.should_show
  const [progress, setProgress] = useState<WizardProgress>(() => {
    const saved = loadWizardProgress(userId) ?? defaultWizardProgress(getLocale(), storedTheme())
    // Server step resumes across devices; local progress keeps the
    // form fields. Never resurrect the returning branch from local
    // state when the server path is not returning_choice.
    const usedBefore = allowReturning ? saved.usedBefore : false
    return {
      ...saved,
      usedBefore,
      status: 'in-progress',
      step: (() => {
        const wanted = initialStep !== undefined
          ? initialStep
          : Math.max(saved.step, onboarding?.step ?? 0)
        const max = usedBefore === true ? 1 : WIZARD_STEP_COUNT - 1
        const min = allowReturning ? 0 : 1
        return Math.min(max, Math.max(min, wanted))
      })(),
      language: saved.language || getLocale(),
      theme: storedTheme(),
    }
  })
  const [providerSecret, setProviderSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [lanRunning, setLanRunning] = useState<boolean | null>(null)
  const [localBackups, setLocalBackups] = useState<LocalBackup[]>([])
  const restoreFileRef = useRef<HTMLInputElement>(null)
  const finishedRef = useRef(false)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const lanTouchedRef = useRef(false)

  const step = progress.step
  const returning = allowReturning && progress.usedBefore === true
  // Guided path without the used-before question renumbers from the
  // language step (internal step indexes stay backend-stable 1..7).
  const stepOffset = allowReturning ? 0 : 1
  const stepLabels = returning
    ? RETURNING_STEP_LABELS
    : GUIDED_STEP_LABELS.slice(stepOffset)
  const totalSteps = stepLabels.length
  const displayStep = step - stepOffset
  const isLast = returning ? step === 1 : step === WIZARD_STEP_COUNT - 1

  // Persist every change so closing/reloading mid-wizard resumes here.
  useEffect(() => {
    if (!finishedRef.current) saveWizardProgress(progress, userId)
  }, [progress, userId])

  // Server is the cross-device truth for step/used_before; local
  // storage only keeps form fields. Fire-and-forget: a failed PATCH
  // must not block setup (next step/close retries the state).
  const serverSyncRef = useRef('')
  useEffect(() => {
    if (finishedRef.current || !onboarding?.should_show) return
    const key = `${progress.step}:${String(progress.usedBefore)}`
    if (serverSyncRef.current === key) return
    serverSyncRef.current = key
    updateOnboarding({
      step: progress.step,
      ...(progress.usedBefore !== null ? { used_before: progress.usedBefore } : {}),
    }).catch(() => { /* retried on next change/close */ })
  }, [progress.step, progress.usedBefore, onboarding?.should_show])

  useEffect(() => {
    headingRef.current?.focus()
    setError(null)
    setNotice(null)
  }, [step])

  // Cross-device resume: the server step survives, but local progress
  // (companyId) does not. Resuming past the company step without a
  // companyId used to strand the CEO step on "create a company
  // first" even though the company created earlier exists on the
  // server (real-use sweep 2026-12-30 03:54). Adopt the existing
  // active company so setup can continue; a fresh/manual run at or
  // before the company step is untouched, so creating a new company
  // there still works exactly as before.
  const companyAdoptTriedRef = useRef(false)
  useEffect(() => {
    if (step < 4 || progress.companyId || progress.employeeId) return
    if (companyAdoptTriedRef.current) return
    companyAdoptTriedRef.current = true
    let cancelled = false
    listCompanies()
      .then((companies) => {
        if (cancelled) return
        const existing = companies.find(
          (c) => c.status === 'active' && !c.deleted,
        )
        if (!existing) return
        setProgress((p) =>
          p.companyId
            ? p
            : {
                ...p,
                companyId: existing.id,
                companyName: p.companyName || existing.name,
              },
        )
        writeSelectedCompany(userId, existing.id)
      })
      .catch(() => { /* CEO step keeps its create-first hint */ })
    return () => {
      cancelled = true
    }
  }, [step, progress.companyId, progress.employeeId, userId])

  // Reflect the real LAN state when that step opens (unless the user
  // already changed the toggle/port in this wizard run).
  useEffect(() => {
    if (step !== 6 || lanTouchedRef.current) return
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

  useEffect(() => {
    if (step !== 1 || progress.usedBefore !== true) return
    let cancelled = false
    listLocalBackups()
      .then((rows) => { if (!cancelled) setLocalBackups(rows) })
      .catch(() => { if (!cancelled) setLocalBackups([]) })
    return () => { cancelled = true }
  }, [step, progress.usedBefore])

  const patch = (values: Partial<WizardProgress>) =>
    setProgress((p) => ({ ...p, ...values }))

  const goTo = (next: number) =>
    patch({
      step: Math.min(
        returning ? 1 : WIZARD_STEP_COUNT - 1,
        Math.max(stepOffset, next),
      ),
    })

  const close = (result: 'completed' | 'skipped') => {
    finishedRef.current = true
    saveWizardProgress({ ...progress, status: result }, userId)
    // Terminal on the server too, so no device auto-opens it again.
    // Manual reopens of a finished account stay terminal server-side.
    updateOnboarding({
      status: result,
      step: progress.step,
      ...(progress.usedBefore !== null ? { used_before: progress.usedBefore } : {}),
    }).catch(() => { /* local state still closes it here */ })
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
        if (progress.usedBefore === null) {
          setError(t("اختر إجابة للمتابعة."))
          return
        }
        goTo(1)
        return
      }
      if (step === 1 && returning) {
        // Continue/restore are explicit choices on this step; the
        // footer Next button is hidden there.
        return
      }
      if (step === 1) {
        if (progress.language !== getLocale()) {
          // Persist the next step first: setLocale reloads the page,
          // and the wizard resumes on the theme step in the new
          // language instead of restarting.
          saveWizardProgress({ ...progress, step: 2, status: 'in-progress' }, userId)
          setLocale(progress.language)
          return
        }
        goTo(2)
        return
      }
      if (step === 2) {
        applyAppTheme(progress.theme, true)
        goTo(3)
        return
      }
      setBusy(true)
      if (step === 3 && !progress.companyId) {
        if (!progress.companyName.trim()) {
          setError(t("أكمل الحقول المطلوبة أو تخطَّ هذه الخطوة."))
          document.getElementById('wizard-company-name')?.focus()
          return
        }
        // Record the provider step on the server BEFORE the company
        // exists: the backend auto-completes onboarding for an
        // account that has a company while its stored step is still
        // the company step, so creating first and syncing after
        // (the step effect) made a mid-wizard reload skip the rest
        // of setup (real-use sweep 2026-12-29 extra). Best-effort
        // with a short cap so offline setup is never blocked.
        await Promise.race([
          updateOnboarding({ step: 4 }).catch(() => undefined),
          new Promise((resolve) => setTimeout(resolve, 3000)),
        ])
        const company = await createCompany(
          progress.companyName.trim(),
          progress.companyDescription.trim(),
        )
        patch({ companyId: company.id, step: 4 })
        writeSelectedCompany(userId, company.id)
        return
      }
      if (step === 4 && !progress.providerId) {
        const name = progress.providerName.trim()
        const baseUrl = progress.providerBaseUrl.trim()
        if (name || baseUrl || providerSecret || progress.providerModel.trim()) {
          // The model is required with a provider: the CEO created on
          // the next step cannot chat or run tasks without one.
          if (!name || !baseUrl || !progress.providerModel.trim()) {
            setError(t("أكمل الحقول المطلوبة أو تخطَّ هذه الخطوة."))
            document.getElementById(!name ? 'wizard-provider-name' : !baseUrl ? 'wizard-provider-url' : 'wizard-provider-model')?.focus()
            return
          }
          const provider = await createProvider(name, baseUrl, providerSecret)
          setProviderSecret('')
          patch({ providerId: provider.id, step: 5 })
          return
        }
        goTo(5)
        return
      }
      if (step === 5 && !progress.employeeId) {
        if (!progress.companyId) {
          setError(t("أنشئ شركة أولًا لإضافة موظف، أو تخطَّ هذه الخطوة."))
          return
        }
        if (!progress.employeeName.trim()) {
          setError(t("أكمل الحقول المطلوبة أو تخطَّ هذه الخطوة."))
          document.getElementById('wizard-employee-name')?.focus()
          return
        }
        const employee = await createEmployee(progress.companyId, {
          name: progress.employeeName.trim(),
          role: progress.employeeRole.trim() || t("الرئيس التنفيذي"),
          system_prompt: null,
          provider_connection_id: progress.providerId,
          provider_model_id: progress.providerId
            ? progress.providerModel.trim() || null
            : null,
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
        patch({ employeeId: employee.id, step: 6 })
        return
      }
      if (step === 6) {
        if (progress.lanEnabled) {
          if (
            !Number.isInteger(progress.lanPort) ||
            progress.lanPort < 1024 ||
            progress.lanPort > 65535
          ) {
            setError(t("يجب أن يكون المنفذ بين 1024 و65535."))
            document.getElementById('wizard-lan-port')?.focus()
            return
          }
          const status = await startLan(progress.lanPort)
          setLanRunning(status.running)
          patch({ lanPort: status.port ?? progress.lanPort, step: 7 })
        } else {
          if (lanRunning) {
            const status = await stopLan()
            setLanRunning(status.running)
          }
          goTo(7)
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

  // One backup meaning only: a single downloadable backup file the
  // user keeps and can restore from this page later. No second
  // local/export pair with overlapping names.
  const handleExport = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await exportBackup()
      setNotice(t("تم تنزيل ملف النسخة الاحتياطية. احتفظ به في مكان آمن."))
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  const handleRestoreFile = async (file: File) => {
    if (busy) return
    if (!window.confirm(t("استيراد هذه النسخة سيستبدل بياناتك الحالية بعد إعادة التشغيل. سيتم حفظ نسخة احتياطية من بياناتك الحالية أولًا. متابعة؟"))) return
    setBusy(true)
    setError(null)
    try {
      await importBackup(file)
      setNotice(t("تم الاستيراد بنجاح. أغلق البرنامج وافتحه من جديد لتطبيق البيانات المستوردة."))
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  const handleRestoreLocal = async (name: string) => {
    if (busy) return
    if (!window.confirm(t("استيراد هذه النسخة سيستبدل بياناتك الحالية بعد إعادة التشغيل. سيتم حفظ نسخة احتياطية من بياناتك الحالية أولًا. متابعة؟"))) return
    setBusy(true)
    setError(null)
    try {
      await restoreLocalBackup(name)
      setNotice(t("تم الاستيراد بنجاح. أغلق البرنامج وافتحه من جديد لتطبيق البيانات المستوردة."))
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="wizard-page" lang={getLocale()} dir={getDirection()}>
      <main className="wizard-card card" aria-labelledby="wizard-title">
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
            aria-valuemax={totalSteps}
            aria-valuenow={displayStep + 1}
            aria-label={t("الخطوة {0} من {1}", { 0: displayStep + 1, 1: totalSteps })}
          >
            <span style={{ width: `${((displayStep + 1) / totalSteps) * 100}%` }} />
          </div>
          <p className="wizard-step-count">
            {t("الخطوة {0} من {1}", { 0: displayStep + 1, 1: totalSteps })}
            {' · '}
            {t(stepLabels[displayStep].label)}
          </p>
          <ol className="wizard-steps">
            {stepLabels.map((item, index) => (
              <li key={item.label}>
                <button
                  type="button"
                  className={`wizard-step-chip ${index === displayStep ? 'active' : ''} ${index < displayStep ? 'done' : ''}`}
                  onClick={() => goTo(index + stepOffset)}
                  disabled={busy}
                  aria-current={index === displayStep ? 'step' : undefined}
                >
                  {index + 1}. {t(item.label)}
                </button>
              </li>
            ))}
          </ol>
        </div>

        <div className="wizard-body">
          {allowReturning && step === 0 && (
            <div className="form">
              <h3>{t("هل استخدمت البرنامج من قبل؟")}</h3>
              <p className="wizard-hint">
                {t("لو هذه أول مرة، سنجهّز كل شيء معك خطوة بخطوة. لو استخدمته من قبل، يمكنك المتابعة كما أنت أو استعادة نسخة احتياطية.")}
              </p>
              <div className="wizard-choice-row" role="radiogroup" aria-label={t("هل استخدمت البرنامج من قبل؟")}>
                <button
                  type="button"
                  role="radio"
                  aria-checked={progress.usedBefore === false}
                  className={`wizard-choice wizard-path-choice ${progress.usedBefore === false ? 'selected' : ''}`}
                  onClick={() => patch({ usedBefore: false })}
                  disabled={busy}
                >
                  <strong>{t("لا، هذه أول مرة")}</strong>
                  <span>{t("ابدأ من الصفر بإعداد موجّه: اللغة والمظهر وشركتك وأول موظف.")}</span>
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={progress.usedBefore === true}
                  className={`wizard-choice wizard-path-choice ${progress.usedBefore === true ? 'selected' : ''}`}
                  onClick={() => patch({ usedBefore: true })}
                  disabled={busy}
                >
                  <strong>{t("نعم، استخدمته من قبل")}</strong>
                  <span>{t("تابع ببياناتك الحالية، أو استعد نسخة احتياطية سابقة.")}</span>
                </button>
              </div>
            </div>
          )}

          {step === 1 && returning && (
            <div className="form">
              <h3>{t("كيف تريد المتابعة؟")}</h3>
              <div className="wizard-choice-row">
                <button type="button" className="wizard-choice wizard-path-choice" onClick={() => close('completed')} disabled={busy}>
                  <strong>{t("المتابعة ببياناتي الحالية")}</strong>
                  <span>{t("ادخل البرنامج كما هو، من غير تغيير أي شيء.")}</span>
                </button>
                <div className="wizard-choice wizard-path-choice wizard-restore-box">
                  <strong>{t("استعادة نسخة احتياطية")}</strong>
                  <span>{t("اختر ملف نسخة احتياطية نزّلته من قبل، أو استعد نسخة محفوظة على هذا الجهاز.")}</span>
                  <label className="btn btn-primary wizard-restore-file">
                    {t("اختيار ملف النسخة الاحتياطية")}
                    <input
                      ref={restoreFileRef}
                      type="file"
                      accept=".zip,application/zip"
                      hidden
                      aria-label={t("اختيار ملف النسخة الاحتياطية")}
                      disabled={busy}
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        e.target.value = ''
                        if (file) void handleRestoreFile(file)
                      }}
                    />
                  </label>
                  {localBackups.length > 0 && (
                    <div className="wizard-local-backups">
                      {localBackups.map((backup) => (
                        <div key={backup.name} className="wizard-local-backup">
                          <span dir="ltr">{backup.name}</span>
                          <button type="button" className="btn btn-secondary btn-sm" disabled={busy}
                            onClick={() => void handleRestoreLocal(backup.name)}>
                            {t("استعادة هذه النسخة")}
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              <button type="button" className="link-button wizard-guided-link" disabled={busy}
                onClick={() => patch({ usedBefore: false, step: 1 })}>
                {t("أو ابدأ الإعداد الموجّه من الصفر")}
              </button>
            </div>
          )}

          {step === 1 && !returning && (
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

          {step === 2 && (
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
                      applyAppTheme(option.value, true)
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

          {step === 3 && (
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

          {step === 4 && (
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
                    <label htmlFor="wizard-provider-model">{t("معرف النموذج")}</label>
                    <input
                      id="wizard-provider-model"
                      type="text"
                      dir="ltr"
                      value={progress.providerModel}
                      onChange={(e) => patch({ providerModel: e.target.value })}
                      disabled={busy}
                      placeholder="gpt-4o-mini"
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

          {step === 5 && (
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

          {step === 6 && (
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

          {step === 7 && (
            <div className="form">
              <h3>{t("نسخة احتياطية واحدة")}</h3>
              <p className="wizard-hint">
                {t("نزّل ملف نسخة احتياطية واحدًا واحتفظ به في مكان آمن. من هذا الملف وحده يمكنك استعادة بياناتك لاحقًا من صفحة البدء.")}
              </p>
              <div className="wizard-action-row">
                <button type="button" className="btn btn-primary" onClick={handleExport} disabled={busy}>
                  {t("تنزيل ملف النسخة الاحتياطية")}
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
            {displayStep > 0 && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => goTo(step - 1)}
                disabled={busy}
              >
                {t("السابق")}
              </button>
            )}
            {!isLast && step >= 1 && !returning && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => goTo(step + 1)}
                disabled={busy}
              >
                {t("تخطي هذه الخطوة")}
              </button>
            )}
            {!(returning && step === 1) && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleContinue}
              disabled={busy || (step === 0 && progress.usedBefore === null)}
            >
              {busy ? t("جاري الحفظ...") : isLast ? t("إنهاء الإعداد") : t("التالي")}
            </button>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}