import { authFetch, getAccessToken } from './auth'
// API client for the 0.4 "meetings & growth" features: meetings, workday
// schedules + morning report, marketplace, visual memory, company template,
// notifications and simulations. Response shapes are normalised tolerantly
// (bare array or {items|results|...}) so minor backend naming differences
// do not break the UI.
import { t } from '../i18n'

export type Rec = Record<string, unknown>

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function headers(json = true): Record<string, string> {
  const token = getAccessToken()
  return {
    ...(json ? { 'Content-Type': 'application/json' } : {}),
    Accept: 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({} as Rec))
    const nested = (error as Rec)?.error as Rec | undefined
    const detail = (error as Rec)?.detail
    throw new Error(
      String(nested?.message || (typeof detail === 'string' ? detail : '') || t("حدث خطأ")),
    )
  }
  if (response.status === 204) return undefined as T
  return response.json().catch(() => undefined as T)
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  return handle(await authFetch(`${API_BASE}${path}`, { ...init, headers: headers() }))
}

const post = <T,>(path: string, body?: unknown) =>
  req<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

/** Extract a list from a bare array or a wrapper object. */
export function asList(data: unknown, ...keys: string[]): Rec[] {
  if (Array.isArray(data)) return data as Rec[]
  if (data && typeof data === 'object') {
    for (const k of [...keys, 'items', 'results', 'data']) {
      const v = (data as Rec)[k]
      if (Array.isArray(v)) return v as Rec[]
    }
  }
  return []
}

const c = (companyId: string) => `/companies/${encodeURIComponent(companyId)}`

// --- Meetings -------------------------------------------------------------
export const listMeetings = async (cid: string) =>
  asList(await req(`${c(cid)}/meetings`), 'meetings')
export const createMeeting = (cid: string, body: Rec) => post<Rec>(`${c(cid)}/meetings`, body)
export const runMeeting = (cid: string, mid: string) =>
  post<Rec>(`${c(cid)}/meetings/${encodeURIComponent(mid)}/run`, {})
export const interveneMeeting = (cid: string, mid: string, message: string) =>
  post<Rec>(`${c(cid)}/meetings/${encodeURIComponent(mid)}/intervene`, { message })
export const approveMeetingActions = (cid: string, mid: string) =>
  post<Rec>(`${c(cid)}/meetings/${encodeURIComponent(mid)}/approve-actions`, {})

// --- Workday schedules + morning report -----------------------------------
export const listSchedules = async (cid: string) =>
  asList(await req(`${c(cid)}/schedules`), 'schedules')
export const createSchedule = (cid: string, body: Rec) => post<Rec>(`${c(cid)}/schedules`, body)
export const updateSchedule = (cid: string, sid: string, body: Rec) =>
  req<Rec>(`${c(cid)}/schedules/${encodeURIComponent(sid)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
export const deleteSchedule = (cid: string, sid: string) =>
  req<void>(`${c(cid)}/schedules/${encodeURIComponent(sid)}`, { method: 'DELETE' })
export const runScheduleNow = (cid: string, sid: string) =>
  post<Rec>(`${c(cid)}/schedules/${encodeURIComponent(sid)}/run-now`, {})
export const morningReport = (cid: string) => req<Rec>(`${c(cid)}/morning-report`)

// --- Marketplace ----------------------------------------------------------
export const getMarketplace = (cid: string) => req<Rec>(`${c(cid)}/marketplace`)
export interface StoreSkill {
  id: string; name: string; slug: string; description: string; repo: string
  repo_url: string; skill_path: string; skill_url: string; stars: number
  forks: number; license: string | null; updated_at: string | null
  vetting_status: string; vetting_findings: string[]; installed: boolean
}
export interface SkillsStore {
  items: StoreSkill[]; total_repositories: number; repositories_scanned: number
  cached: boolean; stale: boolean; fetched_at: string; token_required: boolean
  rate_limit: { remaining: number | null; reset_at: string | null }
}
export const getSkillsStore = async (cid: string, q = '', sort = 'stars', refresh = false) => {
  try {
    // The backend scans GitHub live (many upstream calls), so this
    // can legitimately take a while — but never forever: without a
    // cap the button sat on "Scanning..." with no error or way out.
    return await req<SkillsStore>(
      `${c(cid)}/marketplace/skills-store?q=${encodeURIComponent(q)}` +
      `&sort=${encodeURIComponent(sort)}&refresh=${refresh}`,
      { signal: AbortSignal.timeout(60_000) },
    )
  } catch (e) {
    if (e instanceof DOMException && (e.name === 'TimeoutError' || e.name === 'AbortError')) {
      throw new Error(t("انتهت المهلة"))
    }
    throw e
  }
}
export const installSkillFromUrl = (cid: string, url: string) =>
  post<Rec>(`${c(cid)}/marketplace/install-skill`, { url })
export const installEmployeeTemplate = (cid: string, templateId: string) =>
  post<Rec>(`${c(cid)}/marketplace/employee-template`, { template_id: templateId })

// --- Visual memory --------------------------------------------------------
export const listVisualMemories = async (cid: string) =>
  asList(await req(`${c(cid)}/visual-memories`), 'visual_memories', 'memories')
export const createVisualMemory = (cid: string, body: Rec) =>
  post<Rec>(`${c(cid)}/visual-memories`, body)
/** Fetch the stored image with auth and return an object URL (caller revokes). */
export async function visualMemoryImageUrl(cid: string, vid: string): Promise<string> {
  const r = await authFetch(
    `${API_BASE}${c(cid)}/visual-memories/${encodeURIComponent(vid)}/image`,
    { headers: headers(false) },
  )
  if (!r.ok) throw new Error(t("حدث خطأ"))
  return URL.createObjectURL(await r.blob())
}

// --- Company template -----------------------------------------------------
export const createRetailCodCompany = (body: Rec = {}) =>
  post<Rec>('/companies/from-template/retail-cod', body)

// --- Notifications --------------------------------------------------------
export const listNotifications = async (cid: string) => {
  const data = await req<unknown>(`${c(cid)}/notifications`)
  return { items: asList(data, 'notifications'), raw: (data ?? {}) as Rec }
}
export const subscribeNotifications = (cid: string, subscription: { endpoint: string; keys?: unknown }) =>
  post<Rec>(`${c(cid)}/notifications/subscribe`, subscription)
export const testNotification = (cid: string) =>
  post<Rec>(`${c(cid)}/notifications/test`, {})
export const markNotificationRead = (cid: string, nid: string) =>
  post<Rec>(`${c(cid)}/notifications/${encodeURIComponent(nid)}/read`, {})

// --- Simulations ----------------------------------------------------------
export const listSimulations = async (cid: string) =>
  asList(await req(`${c(cid)}/simulations`), 'simulations')
export const createSimulation = (cid: string, body: Rec) =>
  post<Rec>(`${c(cid)}/simulations`, body)
