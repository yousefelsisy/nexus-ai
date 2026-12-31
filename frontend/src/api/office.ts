import { authFetch, getAccessToken } from './auth'
import { t } from '../i18n'

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export interface RoomItem {
  id: string
  name: string
  x: number
  y: number
  w: number
  h: number
  color?: string
}

export interface DeskItem {
  id: string
  label: string
  x: number
  y: number
  w: number
  h: number
  room_id?: string
  employee_id?: string
}

export interface ZoneItem {
  id: string
  name: string
  x: number
  y: number
  w: number
  h: number
  color?: string
}

export type DecorKind = 'plant' | 'sofa' | 'table' | 'rug' | 'lamp' | 'shelf' | 'board' | 'chair'
/** One piece of furniture/decor the user placed themselves (the office
 *  ships with none; the build catalog is opt-in). */
export interface DecorItem {
  id: string
  kind: DecorKind
  x: number
  y: number
  w: number
  h: number
  color?: string
}
/** User-chosen office floor size in grid cells (persisted in the layout). */
export interface OfficeSize { width: number; depth: number }
export const DEFAULT_OFFICE_SIZE: OfficeSize = { width: 32, depth: 20 }
/** Editing is unrestricted: any office size from 1 cell up. The 512 cap
 *  is only a sane safety bound (rendering / room detection), far beyond
 *  any real layout; it never blocks normal placement or resizing. */
export const OFFICE_MIN_WIDTH = 1
export const OFFICE_MAX_WIDTH = 512
export const OFFICE_MIN_DEPTH = 1
export const OFFICE_MAX_DEPTH = 512

export interface WallItem { id: string; x: number; y: number; w: number; h: number }
export interface DoorItem { id: string; x: number; y: number; w: number; h: number }
export interface OfficeTheme { floor_color: string; wall_color: string; desk_color: string }
export interface DetectedRoomMeta {
  id: string; name: string; x: number; y: number; w: number; h: number
  head_employee_id?: string | null
}
/** Bright daylight office: light wood floor, near-white walls, white desks. */
export const DEFAULT_THEME: OfficeTheme = { floor_color: '#f4eee1', wall_color: '#f0e8d8', desk_color: '#ffffff' }

/** Older saved layouts carrying a previous default palette get the bright
 *  daylight look on display (custom colours are left untouched). */
const LEGACY_DEFAULTS: Record<keyof OfficeTheme, string[]> = {
  floor_color: ['#c8a06b', '#dbe4f0', '#ecd9b8', '#e6d3ae'],
  wall_color: ['#a8bdd6', '#8fa3bf', '#f4f7fb', '#eef3f8'],
  desk_color: ['#b07d4f', '#f7f4ee'],
}
export function brightenTheme(theme?: Partial<OfficeTheme> | null): OfficeTheme {
  const merged = { ...DEFAULT_THEME, ...(theme ?? {}) }
  for (const key of Object.keys(DEFAULT_THEME) as Array<keyof OfficeTheme>) {
    if (LEGACY_DEFAULTS[key].includes((merged[key] ?? '').toLowerCase())) merged[key] = DEFAULT_THEME[key]
  }
  return merged
}

export interface OfficeLayoutData {
  schema_version: number
  rooms: RoomItem[]
  desks: DeskItem[]
  zones: ZoneItem[]
  theme?: OfficeTheme
  walls?: WallItem[]
  doors?: DoorItem[]
  detected_rooms?: DetectedRoomMeta[]
  office_size?: OfficeSize
  decor?: DecorItem[]
}

export interface LayoutPublic {
  id: string
  company_id: string
  schema_version: number
  layout: string
  version: number
  created_at: string
  updated_at: string
}

export interface PresenceItem {
  employee_id: string
  name: string
  title: string
  status: 'working' | 'waiting_approval' | 'waiting_input' | 'blocked' | 'idle' | 'paused'
  status_text: string
  current_task?: {
    id: string
    title: string
    status: string
  } | null
  model_name?: string | null
}

export interface PresenceResponse {
  employees: PresenceItem[]
  unassigned_employees: Array<{ employee_id: string; name: string; role: string }>
  summary?: { pending_approvals: number; waiting_approval_employees: number; working: number }
}

export interface LayoutWithPresenceResponse {
  schema_version: number
  layout: string
  version: number
  employees_placement: Array<{
    employee_id: string
    desk_id: string
    name: string
    role: string
    desk_position: { x: number; y: number; w: number; h: number }
  }>
  unassigned_employees: Array<{ employee_id: string; name: string; role: string }>
}

export interface AssignBody {
  employee_id: string
  desk_id: string | null
}

export interface LayoutUpdateBody {
  layout: string
  version: number
}

export interface OfficeEvent {
  type: 'presence_snapshot' | 'presence_changed' | 'layout_updated'
  data: {
    company_id: string
    employees?: PresenceItem[]
    version?: number
    layout?: OfficeLayoutData
  }
  timestamp: string
}

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error?.error?.message || error.detail || t("حدث خطأ"))
  }
  return response.json()
}

export async function getOfficeLayout(companyId: string): Promise<LayoutPublic> {
  const response = await authFetch(`${API_BASE}/office/${companyId}`, {
    headers: getHeaders(),
  })
  return handle(response)
}

export async function getOfficeLayoutWithPresence(companyId: string): Promise<LayoutWithPresenceResponse> {
  const response = await authFetch(`${API_BASE}/office/${companyId}/with-presence`, {
    headers: getHeaders(),
  })
  return handle(response)
}

export async function updateOfficeLayout(companyId: string, body: LayoutUpdateBody): Promise<LayoutPublic> {
  const response = await authFetch(`${API_BASE}/office/${companyId}`, {
    method: 'PUT',
    headers: getHeaders(),
    body: JSON.stringify(body),
  })
  return handle(response)
}

export async function assignEmployeeToDesk(companyId: string, body: AssignBody): Promise<{ success: boolean }> {
  const response = await authFetch(`${API_BASE}/office/${companyId}/assign`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify(body),
  })
  return handle(response)
}

export async function getOfficePresence(companyId: string): Promise<PresenceResponse> {
  const response = await authFetch(`${API_BASE}/office/${companyId}/presence`, {
    headers: getHeaders(),
  })
  return handle(response)
}

/** Office size for a layout: the saved user choice, or (legacy layouts)
 *  derived from the content with a roomier minimum so old cramped offices
 *  gain breathing space instead of staying stuck at their old bounds. */
export function officeSizeOf(layout: OfficeLayoutData): OfficeSize {
  if (layout.office_size?.width && layout.office_size?.depth) {
    return {
      width: Math.min(OFFICE_MAX_WIDTH, Math.max(OFFICE_MIN_WIDTH, layout.office_size.width)),
      depth: Math.min(OFFICE_MAX_DEPTH, Math.max(OFFICE_MIN_DEPTH, layout.office_size.depth)),
    }
  }
  let maxX = 0
  let maxY = 0
  for (const item of [...layout.rooms, ...layout.desks, ...layout.zones,
    ...(layout.walls ?? []), ...(layout.doors ?? []), ...(layout.decor ?? [])]) {
    maxX = Math.max(maxX, item.x + item.w)
    maxY = Math.max(maxY, item.y + item.h)
  }
  return {
    width: Math.min(OFFICE_MAX_WIDTH, Math.max(28, maxX)),
    depth: Math.min(OFFICE_MAX_DEPTH, Math.max(18, maxY)),
  }
}

export const MAIN_ROOM_ID = 'room_main'

/**
 * The main room is an alias of the office floor itself: it always sits
 * at the origin and spans exactly `office_size`, in BOTH the 2D and 3D
 * views. Legacy layouts may carry it under another id at (0,0); the
 * first such room is the main room. Every other room is an ordinary
 * user-placed room, even one placed at the origin.
 */
export function mainRoomOf(layout: OfficeLayoutData): RoomItem | null {
  return layout.rooms.find((r) => r.id === MAIN_ROOM_ID)
    ?? layout.rooms.find((r) => r.x === 0 && r.y === 0)
    ?? null
}

export function isMainRoom(layout: OfficeLayoutData, roomId: string): boolean {
  return mainRoomOf(layout)?.id === roomId
}

/**
 * Return the layout with its main room normalized to the office floor
 * (canonical id, origin, office_size) and desk room references remapped
 * to match. This is the single source of truth both views render, so a
 * resize/move/rotate of the main room can never show one size in 2D and
 * another in 3D. Layouts with no main room are returned unchanged (the
 * floor still renders from office_size in both views). Idempotent.
 */
export function syncMainRoom(layout: OfficeLayoutData): OfficeLayoutData {
  const main = mainRoomOf(layout)
  if (!main) return layout
  const size = officeSizeOf(layout)
  if (main.id === MAIN_ROOM_ID && main.x === 0 && main.y === 0
    && main.w === size.width && main.h === size.depth) return layout
  return {
    ...layout,
    office_size: size,
    rooms: layout.rooms.map((r) => (r.id === main.id
      ? { ...r, id: MAIN_ROOM_ID, x: 0, y: 0, w: size.width, h: size.depth }
      : r)),
    desks: layout.desks.map((d) => (d.room_id === main.id && main.id !== MAIN_ROOM_ID
      ? { ...d, room_id: MAIN_ROOM_ID }
      : d)),
  }
}

export function parseLayout(layoutJson: string): OfficeLayoutData {
  const raw = JSON.parse(layoutJson) as OfficeLayoutData
  const layout: OfficeLayoutData = {
    ...raw,
    rooms: raw.rooms ?? [], desks: raw.desks ?? [], zones: raw.zones ?? [],
    theme: brightenTheme(raw.theme),
    walls: raw.walls ?? [], doors: raw.doors ?? [], detected_rooms: raw.detected_rooms ?? [],
    decor: raw.decor ?? [],
  }
  layout.office_size = officeSizeOf(layout)
  return syncMainRoom(layout)
}

export function serializeLayout(layout: OfficeLayoutData): string {
  return JSON.stringify(layout)
}

export function createEventSource(companyId: string, onMessage: (event: OfficeEvent) => void): EventSource {
  const token = getAccessToken()
  const url = `${API_BASE}/office/${companyId}/events${token ? `?token=${encodeURIComponent(token)}` : ''}`
  const es = new EventSource(url)
  es.onmessage = (e) => {
    try {
      const event = JSON.parse(e.data) as OfficeEvent
      onMessage(event)
    } catch {
      // Ignore parse errors (heartbeats, etc.)
    }
  }
  es.onerror = () => {
    es.close()
  }
  return es
}