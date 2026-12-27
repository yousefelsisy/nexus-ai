// Selected-company persistence, scoped per account. The old single
// global key leaked one account's company into the next account on a
// shared/LAN device (nav locked on a foreign/dead id, or the wizard
// asking to recreate a company that already existed). The legacy key
// is still read once as a migration hint, but only honoured when the
// company is actually in the signed-in account's list.

export interface CompanyLike {
  id: string
  status: string
}

const LEGACY_KEY = 'selectedCompany'

export function selectedCompanyKey(userId?: string | null): string {
  return userId ? `${LEGACY_KEY}:${userId}` : LEGACY_KEY
}

function readKey(key: string): string | null {
  try {
    const parsed = JSON.parse(localStorage.getItem(key) || 'null')
    return typeof parsed === 'string' && parsed ? parsed : null
  } catch {
    return null
  }
}

export function readSelectedCompany(userId?: string | null): string | null {
  return readKey(selectedCompanyKey(userId)) ?? (userId ? readKey(LEGACY_KEY) : null)
}

export function writeSelectedCompany(
  userId: string | null | undefined,
  companyId: string | null,
): void {
  try {
    if (companyId) {
      localStorage.setItem(selectedCompanyKey(userId), JSON.stringify(companyId))
    } else {
      localStorage.removeItem(selectedCompanyKey(userId))
    }
    // The unscoped key must never resurrect another account's pick.
    if (userId) localStorage.removeItem(LEGACY_KEY)
  } catch {
    /* storage unavailable */
  }
}

/**
 * Which company is selected on login: the remembered one when it is
 * still an active company of this account, otherwise the first
 * active company (list order is oldest-first from the backend).
 * Archived companies never unlock the workspace. Returns null only
 * when the account truly has no active company.
 */
export function pickInitialCompany(
  companies: CompanyLike[],
  storedId: string | null,
  /** Server default_company_id: preferred over list order. */
  defaultId?: string | null,
): string | null {
  const active = companies.filter((c) => c.status !== 'archived')
  if (storedId && active.some((c) => c.id === storedId)) return storedId
  if (defaultId && active.some((c) => c.id === defaultId)) return defaultId
  return active[0]?.id ?? null
}
