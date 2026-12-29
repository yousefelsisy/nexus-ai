// Persisted Getting Started wizard progress. Stored locally so the
// wizard is resumable across reloads/restarts (including the reload a
// language change triggers) and can be reopened later from the
// sidebar. Never store secrets here: the provider API key is sent to
// the backend once and deliberately not persisted in progress.

export type WizardStatus = 'in-progress' | 'skipped' | 'completed'

export interface WizardProgress {
  version: 1
  status: WizardStatus
  step: number
  /** First question: has the user used the program before?
   *  null = not answered yet. Yes leads to continue/restore,
   *  no leads to the guided setup steps. */
  usedBefore: boolean | null
  language: string
  theme: 'light' | 'dark'
  companyId: string | null
  companyName: string
  companyDescription: string
  providerId: string | null
  providerName: string
  providerBaseUrl: string
  /** Model the CEO employee runs on; without it the employee cannot
   *  chat or execute tasks even though a provider is connected. */
  providerModel: string
  employeeId: string | null
  employeeName: string
  employeeRole: string
  lanEnabled: boolean
  lanPort: number
  updatedAt: string
}

export const WIZARD_STORAGE_KEY = 'nexus-getting-started-v1'
export const WIZARD_STEP_COUNT = 8

export function defaultWizardProgress(language = 'en', theme: 'light' | 'dark' = 'light'): WizardProgress {
  return {
    version: 1,
    status: 'in-progress',
    step: 0,
    usedBefore: null,
    language,
    theme,
    companyId: null,
    companyName: '',
    companyDescription: '',
    providerId: null,
    providerName: '',
    providerBaseUrl: '',
    providerModel: '',
    employeeId: null,
    employeeName: '',
    employeeRole: '',
    lanEnabled: false,
    lanPort: 8000,
    updatedAt: new Date().toISOString(),
  }
}

function storageKey(userId?: string | null): string {
  // Per-account progress: a shared/LAN device must not resume (or
  // skip) another account's setup, company included.
  return userId ? `${WIZARD_STORAGE_KEY}:${userId}` : WIZARD_STORAGE_KEY
}

export function loadWizardProgress(userId?: string | null): WizardProgress | null {
  try {
    const raw = localStorage.getItem(storageKey(userId))
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<WizardProgress>
    if (!parsed || typeof parsed !== 'object') return null
    const base = defaultWizardProgress()
    const merged: WizardProgress = { ...base, ...parsed, version: 1 }
    if (!Object.prototype.hasOwnProperty.call(parsed, 'usedBefore')) {
      // Progress saved before the used-before question existed: the
      // old step 0 was language, so shift guided steps by one and
      // treat a started run as the guided (new user) path.
      const oldStep = Number.isInteger(parsed.step) ? (parsed.step as number) : 0
      if (oldStep > 0 || parsed.companyId || parsed.providerId || parsed.employeeId) {
        merged.usedBefore = false
        merged.step = oldStep + 1
      } else {
        merged.usedBefore = null
        merged.step = 0
      }
    }
    merged.step = Math.min(
      WIZARD_STEP_COUNT - 1,
      Math.max(0, Number.isInteger(merged.step) ? merged.step : 0),
    )
    if (!['in-progress', 'skipped', 'completed'].includes(merged.status)) {
      merged.status = 'in-progress'
    }
    return merged
  } catch {
    return null
  }
}

export function saveWizardProgress(progress: WizardProgress, userId?: string | null): void {
  try {
    localStorage.setItem(
      storageKey(userId),
      JSON.stringify({ ...progress, updatedAt: new Date().toISOString() }),
    )
  } catch {
    /* storage unavailable: wizard still works for this session */
  }
}

/**
 * Auto-open on first use (no saved progress) and whenever a previous
 * run was left unfinished. Skipped/completed wizards stay closed and
 * are reopened explicitly from the sidebar.
 */
export function shouldAutoOpenWizard(userId?: string | null): boolean {
  const progress = loadWizardProgress(userId)
  return progress === null || progress.status === 'in-progress'
}

/**
 * Account-aware first-ever check. Local progress alone is not proof
 * of a first run: a new device/browser, a restored backup, or a
 * second account on a shared device has no local progress yet the
 * account may already have companies. Such an account is NOT new —
 * never greet it with the used-before/backup question or ask it to
 * recreate a company; mark onboarding done for the account instead.
 * The one resume case kept: an unfinished wizard whose own created
 * company is in the list (setup genuinely interrupted mid-flow).
 */
export function shouldAutoOpenWizardForAccount(
  userId: string | null | undefined,
  companies: { id: string; status: string }[],
): boolean {
  const progress = loadWizardProgress(userId)
  if (progress && progress.status !== 'in-progress') return false
  if (companies.length > 0) {
    const resumingOwnSetup =
      progress !== null &&
      progress.companyId !== null &&
      companies.some((c) => c.id === progress.companyId)
    if (resumingOwnSetup) return true
    // Existing data = returning account, whatever local storage says.
    const base = progress ?? defaultWizardProgress()
    saveWizardProgress({ ...base, status: 'completed' }, userId)
    return false
  }
  return progress === null || progress.status === 'in-progress'
}
