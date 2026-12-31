// UX bundle API client: actionable notifications, live work status,
// last-day report, plan preview, usage, and device sync (SSE + polling).
// Contracts live in backend/app/ux/router.py (+ features7 notifications).
// Honesty rule mirrored from the backend: provider quota is unknown
// (null), remaining budget is company-scope only — the UI must say so
// instead of inventing a per-model/per-employee balance.
import { authFetch, getAccessToken } from './auth'
import { t, tDynamic } from '../i18n'
import type { PresenceItem } from './office'

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function headers(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({} as Record<string, unknown>))
    const nested = (error as Record<string, unknown>)?.error as Record<string, unknown> | undefined
    const detail = (error as Record<string, unknown>)?.detail
    throw new Error(
      String(nested?.message || (typeof detail === 'string' ? detail : '') || t("حدث خطأ")),
    )
  }
  if (response.status === 204) return undefined as T
  return response.json()
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  return handle(await authFetch(`${API_BASE}${path}`, { ...init, headers: headers() }))
}

const c = (companyId: string) => `/companies/${encodeURIComponent(companyId)}`

// ------------------------------------------------------------ shared bits

export interface ProviderQuota {
  status: 'unknown' | string
  remaining_tokens: number | null
  remaining_requests: number | null
  note: string
}

export interface BudgetPublic {
  monthly_budget_usd: number | null
  current_month_costs_usd: number
  total_costs_usd: number
  remaining_monthly_budget_usd: number | null
  budget_percent_used: number | null
  note: string
}

// ------------------------------------------------------- notifications (3)

export interface NotificationAction {
  type: string
  label: string
  /** Semantic backend route: approvals | tasks | lan_devices | notifications */
  route: string
  params?: Record<string, unknown>
}

export interface ActionableNotification {
  id: string
  company_id: string
  user_id: string
  kind: string
  title: string
  body: string
  is_read: boolean
  related_type: string | null
  related_id: string | null
  data: Record<string, unknown>
  action: NotificationAction | null
  created_at: string
  updated_at: string
}

export async function listActionableNotifications(
  companyId: string,
): Promise<{ notifications: ActionableNotification[]; unread_count: number }> {
  const data = await req<{ notifications?: ActionableNotification[]; unread_count?: number }>(
    `${c(companyId)}/notifications`,
  )
  return { notifications: data.notifications ?? [], unread_count: data.unread_count ?? 0 }
}

export const markNotificationReadUx = (companyId: string, notificationId: string) =>
  req<ActionableNotification>(
    `${c(companyId)}/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: 'POST', body: '{}' },
  )

export const markAllNotificationsRead = (companyId: string) =>
  req<{ marked_read?: number }>(`${c(companyId)}/notifications/read-all`, {
    method: 'POST',
    body: '{}',
  })

export const deleteNotification = (companyId: string, notificationId: string) =>
  req<{ deleted?: number }>(
    `${c(companyId)}/notifications/${encodeURIComponent(notificationId)}`,
    { method: 'DELETE' },
  )

export const clearNotifications = (companyId: string) =>
  req<{ deleted?: number }>(`${c(companyId)}/notifications`, { method: 'DELETE' })

/** Backend semantic route -> app view. Unknown routes stay in place. */
export const NOTIFICATION_ROUTE_VIEWS: Record<string, string> = {
  approvals: 'approvals',
  tasks: 'tasks',
  lan_devices: 'pair',
  notifications: 'adminboard',
}

export function notificationView(n: ActionableNotification): string | null {
  if (!n.action?.route) return null
  return NOTIFICATION_ROUTE_VIEWS[n.action.route] ?? null
}

const ACTION_LABELS: Record<string, string> = {
  open_approval: "مراجعة طلب الموافقة",
  open_task: "فتح المهمة",
  open_devices: "مراجعة الأجهزة",
  open_notifications: "فتح الإشعارات",
}

export function notificationActionLabel(n: ActionableNotification): string {
  if (!n.action) return t("فتح")
  const key = ACTION_LABELS[n.action.type]
  return key ? t(key) : n.action.label || t("فتح")
}

/**
 * "What is needed from you" line, derived from kind/action/data — never
 * from parsing the free-text body. Returns null when nothing is needed
 * (pure FYI), so the UI does not fake an action.
 */
export function notificationNeeded(n: ActionableNotification): string | null {
  const route = n.action?.route
  if (route === 'approvals' || n.kind.includes('approval')) {
    return t("المطلوب منك: مراجعة طلب الموافقة واتخاذ قرار.")
  }
  if (route === 'lan_devices' || n.kind === 'new_device') {
    return t("المطلوب منك: التأكد أن هذا الجهاز جهازك.")
  }
  if (n.kind.includes('blocked') || n.kind.includes('failed')) {
    return t("المطلوب منك: فتح المهمة ومعرفة سبب التوقف.")
  }
  if (n.kind.includes('waiting') || n.kind.includes('input')) {
    return t("المطلوب منك: الرد على الموظف حتى يكمل عمله.")
  }
  if (route === 'tasks') return t("المطلوب منك: فتح المهمة لمتابعة حالتها.")
  return null
}

/**
 * Localized title/body for the notification kinds the backend
 * generates. Backend title/body are English templates ("Approval
 * required", 'Task "X" is waiting…'); rendering them raw leaks
 * English into every other locale, so known kinds are rebuilt from
 * kind + data (task title stays as the user wrote it). Unknown kinds
 * fall back to the backend text via tDynamic.
 */
export function notificationTitle(n: ActionableNotification): string {
  if (n.kind.includes('approval')) {
    return n.data?.approval_type === 'budget' || /budget/i.test(n.title)
      ? t("موافقة ميزانية")
      : t("موافقة يدوية مطلوبة")
  }
  if (n.kind === 'task_completed') return t("مكتملة")
  if (n.kind === 'new_device') return `${t("الجهاز")} · ${t("تسجيل الدخول")}`
  if (n.kind === 'test') return t("تم إرسال إشعار تجريبي")
  return tDynamic(n.title)
}

export function notificationBody(n: ActionableNotification): string {
  const taskTitle = typeof n.data?.task_title === 'string' ? n.data.task_title : null
  if (n.kind.includes('approval')) {
    const state = n.data?.approval_type === 'budget' || /budget/i.test(n.title)
      ? t("موافقة ميزانية")
      : t("ينتظر الموافقة")
    return taskTitle ? `«${taskTitle}» · ${state}` : state
  }
  if (n.kind === 'task_completed') {
    return taskTitle ? `«${taskTitle}» · ${t("مكتملة")}` : t("مكتملة")
  }
  if (n.kind === 'new_device') {
    // Keep the security-relevant facts (address + agent) from the
    // backend body, drop the English sentence around them.
    const m = /from (.+?) \((.+?)\)\./.exec(n.body || '')
    return m ? `${m[1]} (${m[2]})` : ''
  }
  if (n.kind === 'test') return ''
  return tDynamic(n.body)
}

/**
 * Hand the notification target to the destination page (highlight /
 * open drawer) and wake it if it is already mounted — a page that
 * only reads sessionStorage on mount would miss a click made while
 * already standing on it.
 */
export const FOCUS_EVENT = 'nexus-focus-target'

export function stashNotificationFocus(n: ActionableNotification): string | null {
  const view = notificationView(n)
  if (!view) return null
  try {
    sessionStorage.setItem('nexus-focus', JSON.stringify({
      view,
      approval_id: n.action?.params?.approval_id ?? null,
      task_id: n.action?.params?.task_id ?? (n.related_type === 'task' ? n.related_id : null),
    }))
  } catch { /* ignore */ }
  window.dispatchEvent(new CustomEvent(FOCUS_EVENT))
  return view
}

// -------------------------------------------------------- work status (4)

export interface WorkStatusSummary {
  employees_total: number
  employees_active: number
  working: number
  waiting_approval: number
  waiting_input: number
  blocked: number
  idle: number
  tasks_by_status: Record<string, number>
  active_tasks: number
  pending_approvals: number
  unread_notifications: number
}

export interface WorkStatus {
  company_id: string
  generated_at: string
  employees: PresenceItem[]
  active_tasks: Array<{
    id: string; employee_id: string; title: string; status: string
    updated_at: string | null
  }>
  pending_approvals: Array<{
    id: string; task_id: string | null; approval_type: string
    status: string; reason: string | null; requested_at: string | null
  }>
  summary: WorkStatusSummary
  live: { poll_url: string; events_url: string; recommended_poll_seconds: number }
}

export const getWorkStatus = (companyId: string) =>
  req<WorkStatus>(`${c(companyId)}/work-status`)

// -------------------------------------------------------- daily report (10)

export interface UsageBucket {
  tasks_finished: number
  tasks_with_usage: number
  tasks_without_recorded_usage: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  recorded_cost_usd: number
  cost_complete: boolean
}

export interface UsageByEmployee extends UsageBucket {
  employee_id: string
  name: string
  role: string
  status: string
  current_model_id: string | null
  per_task_cap_usd: number | null
  remaining_budget_usd: number | null
  remaining_budget_scope: string
  company_remaining_monthly_budget_usd: number | null
  provider_quota: ProviderQuota
}

export interface UsageByModel extends UsageBucket {
  provider_connection_id: string | null
  provider_name: string | null
  model_id: string | null
  model_label: string
  pricing_known: boolean
  employee_ids: string[]
  remaining_budget_usd: number | null
  remaining_budget_scope: string
  company_remaining_monthly_budget_usd: number | null
  provider_quota: ProviderQuota
}

export interface UsageSummary {
  totals: UsageBucket
  by_employee: UsageByEmployee[]
  by_model: UsageByModel[]
  budget: BudgetPublic
  provider_quota: ProviderQuota
  usage_scope: string
  excluded_sources: string[]
  note: string
}

export interface DailyReport {
  company_id: string
  date: string
  timezone_label: string
  is_complete_day: boolean
  summary: string
  tasks: {
    created: number; started: number; finished: number
    completed: number; failed: number; cancelled: number; open_now: number
  }
  approvals: { requested: number; approved: number; rejected: number; pending_now: number }
  notifications: { received: number; unread_now: number }
  employees: Array<{
    employee_id: string; name: string; role: string
    tasks_created: number; tasks_completed: number; tasks_failed: number
    tasks_cancelled: number; total_tokens: number; recorded_cost_usd: number
  }>
  usage: UsageSummary
}

/** Minutes east of UTC for the browser zone (Cairo = +120/+180). */
export function tzOffsetMinutes(now = new Date()): number {
  return -now.getTimezoneOffset()
}

export const getDailyReport = async (companyId: string, date?: string) => {
  const params = new URLSearchParams({ tz_offset_minutes: String(tzOffsetMinutes()) })
  if (date) params.set('date', date)
  const r = await req<Partial<DailyReport>>(`${c(companyId)}/daily-report?${params}`)
  // A partial/malformed payload must never crash the shell prompt:
  // missing counters read as 0, missing lists as empty.
  const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : 0)
  const tasks = (r.tasks ?? {}) as Record<string, unknown>
  const approvals = (r.approvals ?? {}) as Record<string, unknown>
  const notifications = (r.notifications ?? {}) as Record<string, unknown>
  const usage = (r.usage ?? {}) as Partial<UsageSummary>
  const totals = (usage.totals ?? {}) as Record<string, unknown>
  return {
    ...r,
    date: r.date ?? '',
    tasks: {
      created: num(tasks.created), started: num(tasks.started),
      finished: num(tasks.finished), completed: num(tasks.completed),
      failed: num(tasks.failed), cancelled: num(tasks.cancelled),
      open_now: num(tasks.open_now),
    },
    approvals: {
      requested: num(approvals.requested), approved: num(approvals.approved),
      rejected: num(approvals.rejected), pending_now: num(approvals.pending_now),
    },
    notifications: {
      received: num(notifications.received), unread_now: num(notifications.unread_now),
    },
    employees: Array.isArray(r.employees) ? r.employees : [],
    usage: {
      ...usage,
      totals: {
        ...totals,
        total_tokens: num(totals.total_tokens),
        recorded_cost_usd: num(totals.recorded_cost_usd),
      },
    },
  } as DailyReport
}

// -------------------------------------------------------- plan preview (12)

export interface PlanPreviewStep {
  index: number
  title: string
  prompt: string
  employee: { id: string; name: string; role: string; status: string } | null
  provider_name: string | null
  model_id: string | null
  estimate: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
    estimated_cost_usd: number | null
    pricing_known: boolean
    is_estimate: boolean
    method: string
  }
  budget_check: { employee_per_task_cap_usd: number | null; within_employee_cap: boolean | null }
  provider_quota: ProviderQuota
  warnings: string[]
}

export interface PlanPreview {
  company_id: string
  title: string | null
  goal: string | null
  creates_nothing: boolean
  executed: boolean
  steps: PlanPreviewStep[]
  totals: {
    steps: number
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
    estimated_cost_usd: number | null
    known_cost_subtotal_usd: number
    pricing_complete: boolean
    is_estimate: boolean
  }
  budget: BudgetPublic & {
    projected_remaining_monthly_budget_usd: number | null
    within_company_budget: boolean | null
  }
  approval_required: boolean
  approval_reasons: string[]
  can_run: boolean
  blockers: string[]
  provider_quota: ProviderQuota
  assumptions: string[]
}

export interface PlanPreviewInput {
  title?: string
  goal: string
  employee_ids?: string[]
  steps?: Array<{
    title?: string; prompt?: string; employee_id?: string
    expected_completion_tokens?: number
  }>
  expected_completion_tokens_per_step?: number
}

export const planPreview = (companyId: string, body: PlanPreviewInput) =>
  req<PlanPreview>(`${c(companyId)}/plan-preview`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

// --------------------------------------------------------------- usage (12)

export type UsagePeriod = 'last_day' | 'last_7_days' | 'last_30_days' | 'current_month' | 'all_time'

export interface UsageReport extends UsageSummary {
  company_id: string
  generated_at: string
  period: { kind: UsagePeriod; start_at: string | null; end_at: string; timezone: string }
}

export const getUsage = (companyId: string, period: UsagePeriod = 'last_30_days') =>
  req<UsageReport>(`${c(companyId)}/usage?period=${encodeURIComponent(period)}`)

// ---------------------------------------------------------- device sync (14)

export interface SyncEvent {
  event_id: string
  type: string // task.updated | notification.created | notification.updated | approval.updated
  entity_type: string
  entity_id: string
  occurred_at: string
  data: Record<string, unknown>
}

export interface SyncPage {
  company_id: string
  generated_at: string
  events: SyncEvent[]
  next_cursor: string | null
  has_more: boolean
  page_direction: 'latest' | 'forward'
  unread_notifications: number
  pending_approvals: number
  snapshot: {
    active_tasks: Array<Record<string, unknown>>
    latest_notifications: ActionableNotification[]
    unread_notifications: number
    pending_approvals: number
  } | null
}

export const syncPoll = (companyId: string, cursor?: string | null) => {
  const params = new URLSearchParams()
  if (cursor) params.set('cursor', cursor)
  const qs = params.toString()
  return req<SyncPage>(`${c(companyId)}/sync${qs ? `?${qs}` : ''}`)
}

export type SyncStatus = 'live' | 'polling' | 'offline'

const lastSyncStatus = new Map<string, SyncStatus>()

/** Last known sync state for a company, so a strip that remounts
 *  (e.g. returning from the office) does not claim "periodic" while
 *  the stream is actually live. */
export function getSyncStatus(companyId: string): SyncStatus {
  return lastSyncStatus.get(companyId) ?? 'polling'
}

export const SYNC_EVENT = 'nexus-sync'
export const SYNC_STATUS_EVENT = 'nexus-sync-status'

export interface SyncBroadcast {
  companyId: string
  page: SyncPage
  /** True for the first snapshot page after (re)connect — not "new" news. */
  snapshot: boolean
}

function cursorKey(companyId: string, userId?: string | null) {
  return `nexus-sync-cursor:${userId || 'anon'}:${companyId}`
}

/**
 * One sync subscription per company for the whole app: SSE first
 * (/sync/events?token=, EventSource cannot set headers), automatic
 * polling fallback (/sync?cursor= every 10s) when the stream errors,
 * and a retry of SSE after a minute of polling. Every page is
 * broadcast on window as SYNC_EVENT; connection state as
 * SYNC_STATUS_EVENT. Returns a stop function.
 */
export function startCompanySync(
  companyId: string,
  userId?: string | null,
  onPage?: (b: SyncBroadcast) => void,
): () => void {
  let stopped = false
  let source: EventSource | null = null
  let pollTimer: ReturnType<typeof setInterval> | null = null
  let retryTimer: ReturnType<typeof setTimeout> | null = null
  let firstPage = true
  let cursor: string | null = null
  try { cursor = localStorage.getItem(cursorKey(companyId, userId)) } catch { /* ignore */ }

  const setStatus = (status: SyncStatus) => {
    if (stopped) return
    lastSyncStatus.set(companyId, status)
    window.dispatchEvent(new CustomEvent(SYNC_STATUS_EVENT, { detail: { companyId, status } }))
  }
  const deliver = (page: SyncPage) => {
    // A page queued before stop() (company/user switch) must not be
    // broadcast as if it belonged to the new context.
    if (stopped) return
    if (page.next_cursor) {
      cursor = page.next_cursor
      try { localStorage.setItem(cursorKey(companyId, userId), cursor) } catch { /* ignore */ }
    }
    const broadcast: SyncBroadcast = {
      companyId,
      page,
      snapshot: firstPage || page.page_direction === 'latest',
    }
    firstPage = false
    window.dispatchEvent(new CustomEvent(SYNC_EVENT, { detail: broadcast }))
    onPage?.(broadcast)
  }

  const startPolling = () => {
    if (stopped || pollTimer) return
    setStatus('polling')
    let inFlight = false
    const tick = () => {
      // Overlapping polls can resolve out of order and regress the
      // cursor, redelivering events; one at a time only.
      if (inFlight) return
      inFlight = true
      syncPoll(companyId, cursor)
        .then(page => { if (!stopped) { setStatus('polling'); deliver(page) } })
        .catch(() => { if (!stopped) setStatus('offline') })
        .finally(() => { inFlight = false })
    }
    tick()
    pollTimer = setInterval(tick, 10_000)
    // Give SSE another chance after a minute (server restart, LAN drop).
    retryTimer = setTimeout(() => {
      if (pollTimer) clearInterval(pollTimer)
      pollTimer = null
      startSse()
    }, 60_000)
  }

  const startSse = () => {
    if (stopped || typeof EventSource === 'undefined') { startPolling(); return }
    const token = getAccessToken()
    const params = new URLSearchParams()
    if (token) params.set('token', token)
    if (cursor) params.set('cursor', cursor)
    source = new EventSource(`${API_BASE}${c(companyId)}/sync/events?${params}`)
    source.addEventListener('sync', (e: MessageEvent) => {
      try {
        setStatus('live')
        deliver(JSON.parse(e.data) as SyncPage)
      } catch { /* heartbeat / malformed frame */ }
    })
    source.onerror = () => {
      source?.close()
      source = null
      if (!stopped) startPolling()
    }
  }

  startSse()
  return () => {
    stopped = true
    lastSyncStatus.delete(companyId)
    source?.close()
    if (pollTimer) clearInterval(pollTimer)
    if (retryTimer) clearTimeout(retryTimer)
  }
}
