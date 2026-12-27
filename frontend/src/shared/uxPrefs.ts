// UI preferences (features 9 + 15): simple/advanced mode, accent
// colour, font size, sidebar order/visibility and dashboard card
// order/visibility. Persisted per user in localStorage; applied via
// CSS variables + data attributes so every section follows without
// prop drilling. Nothing here is sent to the backend — it is a
// per-device display choice, and the UI says so.
import { useEffect, useState } from 'react'

export type UiMode = 'simple' | 'advanced'

export interface UiPrefs {
  mode: UiMode
  accent: string
  fontScale: number // 0.9 .. 1.25
  /** View ids in the user's preferred sidebar order (subset allowed). */
  sidebarOrder: string[]
  hiddenNav: string[]
  /** Dashboard stat-card ids in preferred order. */
  cardOrder: string[]
  hiddenCards: string[]
}

export const DEFAULT_PREFS: UiPrefs = {
  mode: 'advanced',
  accent: '#d97706',
  fontScale: 1,
  sidebarOrder: [],
  hiddenNav: [],
  cardOrder: [],
  hiddenCards: ['running', 'approvals', 'admin'],
}

export const ACCENT_CHOICES = ['#e9a13b', '#22d3ee', '#3b82f6', '#22c55e', '#a855f7', '#ef4444', '#ec4899']

/** Nav entries that can never be hidden: without them a user with no
 *  company yet could not create/open one from the sidebar. */
export const ESSENTIAL_NAV = ['dashboard', 'companies', 'settings']

/** Views hidden in simple mode (still reachable via search/shortcuts). */
export const ADVANCED_ONLY_VIEWS = [
  'departments', 'boards', 'adminboard', 'features7', 'tools', 'skills', 'memory',
]

const KEY = 'nexus-ui-prefs-v1'
export const PREFS_EVENT = 'nexus-ui-prefs'

function storageKey(userId?: string | null) {
  return userId ? `${KEY}:${userId}` : KEY
}

function idList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  // Drop non-strings/duplicates from hand-edited or stale storage so
  // ordering/hiding never sees the same id twice.
  return [...new Set(value.filter((x): x is string => typeof x === 'string'))]
}

export function loadPrefs(userId?: string | null): UiPrefs {
  try {
    const raw = localStorage.getItem(storageKey(userId))
    if (!raw) return { ...DEFAULT_PREFS, sidebarOrder: [], hiddenNav: [], cardOrder: [], hiddenCards: [...DEFAULT_PREFS.hiddenCards] }
    const parsed = JSON.parse(raw) as Partial<UiPrefs>
    return {
      mode: parsed.mode === 'simple' ? 'simple' : 'advanced',
      fontScale: Math.min(1.25, Math.max(0.9, Number(parsed.fontScale) || 1)),
      accent: /^#[0-9a-f]{6}$/i.test(parsed.accent || '') ? (parsed.accent as string) : DEFAULT_PREFS.accent,
      sidebarOrder: idList(parsed.sidebarOrder),
      hiddenNav: idList(parsed.hiddenNav),
      cardOrder: idList(parsed.cardOrder),
      hiddenCards: idList(parsed.hiddenCards),
    }
  } catch {
    return { ...DEFAULT_PREFS, sidebarOrder: [], hiddenNav: [], cardOrder: [], hiddenCards: [...DEFAULT_PREFS.hiddenCards] }
  }
}

export function savePrefs(prefs: UiPrefs, userId?: string | null): void {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(prefs))
  } catch { /* storage unavailable: prefs still apply this session */ }
  applyPrefs(prefs)
  window.dispatchEvent(new CustomEvent(PREFS_EVENT, { detail: { prefs, userId: userId || null } }))
}

export function applyPrefs(prefs: UiPrefs): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.dataset.uiMode = prefs.mode
  root.style.setProperty('--amber', prefs.accent)
  root.style.setProperty('--color-accent', prefs.accent)
  // Keep the darker accent shade (tour progress, warnings) in step
  // with a custom accent instead of staying amber.
  const m = /^#([0-9a-f]{6})$/i.exec(prefs.accent)
  if (m) {
    const n = parseInt(m[1], 16)
    const shade = [16, 8, 0].map(shift => Math.round(((n >> shift) & 255) * 0.72))
    root.style.setProperty('--amber-dark', `rgb(${shade.join(',')})`)
  }
  root.style.fontSize = `${Math.round(16 * prefs.fontScale)}px`
}

/** Order `ids` by the saved preference; unknown/new ids keep their
 *  natural order at the end, stale saved ids are dropped. */
export function applyOrder<T extends { id: string }>(items: T[], order: string[]): T[] {
  if (!order.length) return items
  const rank = new Map(order.map((id, i) => [id, i]))
  return [...items].sort(
    (a, b) => (rank.get(a.id) ?? order.length + items.indexOf(a)) -
      (rank.get(b.id) ?? order.length + items.indexOf(b)),
  )
}

export function moveId(order: string[], allIds: string[], id: string, dir: -1 | 1): string[] {
  const full = applyOrder(allIds.map(x => ({ id: x })), order).map(x => x.id)
  const i = full.indexOf(id)
  const j = i + dir
  if (i < 0 || j < 0 || j >= full.length) return full
  ;[full[i], full[j]] = [full[j], full[i]]
  return full
}

export function useUiPrefs(userId?: string | null): [UiPrefs, (p: UiPrefs) => void] {
  const [prefs, setPrefs] = useState<UiPrefs>(() => loadPrefs(userId))
  useEffect(() => {
    const loaded = loadPrefs(userId)
    setPrefs(loaded)
    applyPrefs(loaded)
  }, [userId])
  useEffect(() => {
    // Only follow preference changes saved for this same user; a late
    // save from a previous account must not restyle the new one.
    const on = (e: Event) => {
      const detail = (e as CustomEvent<{ prefs: UiPrefs; userId: string | null }>).detail
      if (detail && (detail.userId || null) === (userId || null)) setPrefs(detail.prefs)
    }
    window.addEventListener(PREFS_EVENT, on)
    return () => window.removeEventListener(PREFS_EVENT, on)
  }, [userId])
  const update = (next: UiPrefs) => {
    setPrefs(next)
    savePrefs(next, userId)
  }
  return [prefs, update]
}
