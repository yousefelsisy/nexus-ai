import { officeSizeOf, type OfficeLayoutData, type RoomItem, type DeskItem, type ZoneItem, type DecorItem, type DecorKind, type PresenceItem } from '../api/office'

export const GRID_SIZE = 20
export const DESK_MIN_W = 3
export const DESK_MIN_H = 2
export const ROOM_MIN_W = 4
export const ROOM_MIN_H = 3

export function snapToGrid(value: number): number {
  const result = Math.round(value / GRID_SIZE) * GRID_SIZE
  return Object.is(result, -0) ? 0 : result
}

export function snapRect(x: number, y: number, w: number, h: number) {
  return {
    x: snapToGrid(x),
    y: snapToGrid(y),
    w: Math.max(DESK_MIN_W, snapToGrid(w)),
    h: Math.max(DESK_MIN_H, snapToGrid(h)),
  }
}

export function generateId(prefix: string): string {
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`
}

export function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/)
  // For Arabic names, take first 2 chars of first word
  // For Latin names, take first letter of first two words
  const hasArabic = /[\u0600-\u06FF]/.test(name)
  if (hasArabic && parts[0]) {
    return parts[0].slice(0, 2)
  }
  return parts
    .slice(0, 2)
    .map((n) => n[0])
    .join('')
    .toUpperCase()
}

export function getPresenceColor(status: PresenceItem['status']): string {
  switch (status) {
    case 'working':
      return '#22c55e'
    case 'waiting_approval':
      return '#f59e0b'
    case 'waiting_input':
      return '#3b82f6'
    case 'blocked':
      return '#ef4444'
    case 'paused':
      return '#64748b'
    case 'idle':
    default:
      return '#9ca3af'
  }
}

export function getPresenceColorWithOpacity(status: PresenceItem['status'], opacity = 1): string {
  const color = getPresenceColor(status)
  return color.replace(')', `, ${opacity})`).replace('rgb', 'rgba').replace('#', 'rgba(')
}

export function getPresencePulseClass(status: PresenceItem['status']): string {
  if (status === 'working') return 'presence-pulse-green'
  if (status === 'waiting_approval') return 'presence-pulse-amber'
  if (status === 'blocked') return 'presence-pulse-red'
  return ''
}

export function truncateWithTooltip(text: string, maxLength: number): { display: string; tooltip: string | null } {
  if (text.length <= maxLength) return { display: text, tooltip: null }
  return { display: text.slice(0, maxLength - 1) + '…', tooltip: text }
}

export function getRoomAt(layout: OfficeLayoutData, x: number, y: number): RoomItem | null {
  for (const room of layout.rooms) {
    if (x >= room.x && x < room.x + room.w && y >= room.y && y < room.y + room.h) {
      return room
    }
  }
  return null
}

export function getDeskAt(layout: OfficeLayoutData, x: number, y: number): DeskItem | null {
  for (const desk of layout.desks) {
    if (x >= desk.x && x < desk.x + desk.w && y >= desk.y && y < desk.y + desk.h) {
      return desk
    }
  }
  return null
}

export function getZoneAt(layout: OfficeLayoutData, x: number, y: number): ZoneItem | null {
  for (const zone of layout.zones) {
    if (x >= zone.x && x < zone.x + zone.w && y >= zone.y && y < zone.y + zone.h) {
      return zone
    }
  }
  return null
}

export function findSelectedItem(
  layout: OfficeLayoutData,
  selectedId: string
): { type: 'room' | 'desk' | 'zone' | 'decor'; item: RoomItem | DeskItem | ZoneItem | DecorItem } | null {
  const desk = layout.desks.find((d) => d.id === selectedId)
  if (desk) return { type: 'desk', item: desk }
  const decor = (layout.decor ?? []).find((d) => d.id === selectedId)
  if (decor) return { type: 'decor', item: decor }
  const zone = layout.zones.find((z) => z.id === selectedId)
  if (zone) return { type: 'zone', item: zone }
  const room = layout.rooms.find((r) => r.id === selectedId)
  if (room) return { type: 'room', item: room }
  return null
}

export function getDecorAt(layout: OfficeLayoutData, x: number, y: number): DecorItem | null {
  const items = layout.decor ?? []
  for (let i = items.length - 1; i >= 0; i--) {
    const d = items[i]
    if (x >= d.x && x < d.x + d.w && y >= d.y && y < d.y + d.h) return d
  }
  return null
}

export function rectsOverlap(
  ax: number,
  ay: number,
  aw: number,
  ah: number,
  bx: number,
  by: number,
  bw: number,
  bh: number
): boolean {
  return ax < bx + bw && ax + aw > bx && ay < by + bh && ay + ah > by
}

export function wouldOverlapDesk(layout: OfficeLayoutData, deskId: string, x: number, y: number, w: number, h: number): boolean {
  for (const desk of layout.desks) {
    if (desk.id === deskId) continue
    if (rectsOverlap(x, y, w, h, desk.x, desk.y, desk.w, desk.h)) return true
  }
  return false
}

export function wouldOverlapRoom(layout: OfficeLayoutData, roomId: string, x: number, y: number, w: number, h: number): boolean {
  for (const room of layout.rooms) {
    if (room.id === roomId) continue
    if (rectsOverlap(x, y, w, h, room.x, room.y, room.w, room.h)) return true
  }
  return false
}

export function wouldOverlapZone(layout: OfficeLayoutData, zoneId: string, x: number, y: number, w: number, h: number): boolean {
  for (const zone of layout.zones) {
    if (zone.id === zoneId) continue
    if (rectsOverlap(x, y, w, h, zone.x, zone.y, zone.w, zone.h)) return true
  }
  return false
}

export function clampToGrid(value: number, min: number = 0): number {
  const snapped = snapToGrid(value)
  return Math.max(min, snapped)
}

export function layoutToCanvasSize(layout: OfficeLayoutData): { width: number; height: number } {
  const size = officeSizeOf(layout)
  return { width: size.width * GRID_SIZE, height: size.depth * GRID_SIZE }
}

/** Smallest office that still contains every placed item (rooms excluded:
 *  the main room follows the office size). Shrinking clamps to this. */
export function contentBounds(layout: OfficeLayoutData): { width: number; depth: number } {
  let width = 0
  let depth = 0
  for (const item of [...layout.desks, ...layout.zones, ...(layout.walls ?? []),
    ...(layout.doors ?? []), ...(layout.decor ?? [])]) {
    width = Math.max(width, item.x + item.w)
    depth = Math.max(depth, item.y + item.h)
  }
  return { width, depth }
}

export function deskHasEmployee(desk: DeskItem): boolean {
  return !!desk.employee_id
}

// ---- Bright-office visuals: zones, palettes, calm walking cycle ----

export type ZoneKind = 'meeting' | 'lounge' | 'cafeteria' | 'playground' | 'generic'

/** Classify a layout zone by id/name (Arabic + English) for floorplan
 *  colours/furniture. Purely visual; unknown zones stay generic. */
export function zoneKind(zone: { id: string; name: string }): ZoneKind {
  const s = `${zone.id} ${zone.name}`.toLowerCase()
  if (/meeting|\u0627\u062c\u062a\u0645\u0627\u0639/.test(s)) return 'meeting'
  if (/cafeteria|cafe|coffee|\u0643\u0627\u0641\u064a\u062a|\u0643\u0627\u0641\u064a\u0647|\u0642\u0647\u0648\u0629|\u0645\u0637\u0639\u0645/.test(s)) return 'cafeteria'
  if (/playground|play|game|\u0644\u0639\u0628|\u0623\u0644\u0639\u0627\u0628|\u0627\u0644\u0639\u0627\u0628/.test(s)) return 'playground'
  if (/lounge|rest|relax|\u0627\u0633\u062a\u0631\u0627\u062d|\u0631\u0627\u062d\u0629|\u062c\u0644\u0648\u0633/.test(s)) return 'lounge'
  return 'generic'
}

export const ZONE_KIND_COLORS: Record<ZoneKind, string> = {
  meeting: '#f59e0b',
  lounge: '#22c55e',
  cafeteria: '#f97316',
  playground: '#3b82f6',
  generic: '#8b5cf6',
}

export function hashEmployeeId(id: string): number {
  let h = 0
  for (let i = 0; i < id.length; i++) h = ((h << 5) - h + id.charCodeAt(i)) | 0
  return Math.abs(h)
}

export interface CharacterPalette {
  skin: string; hair: string; shirt: string; pants: string; shoes: string; hairStyle: number
}

const SKIN_TONES = ['#ffdfc4', '#f1c27d', '#e0ac69', '#c68642', '#a0663a', '#7c4a2d']
const HAIR_COLORS = ['#1c1917', '#2d1b0e', '#4a301a', '#6b4423', '#8b5e3c', '#b08968', '#d6ccc2', '#7c3f21']
const SHIRT_COLORS = ['#2563eb', '#ea580c', '#16a34a', '#9333ea', '#db2777', '#0891b2', '#eab308', '#0d9488', '#dc2626', '#4f46e5']
const PANTS_COLORS = ['#334155', '#1f2937', '#475569', '#3b2f4a', '#5b4632', '#155e75']
const SHOE_COLORS = ['#111827', '#f8fafc', '#b45309', '#dc2626', '#2563eb']

/** Deterministic per-employee look (same in 2D and 3D). */
export function characterPalette(employeeId: string): CharacterPalette {
  const h = hashEmployeeId(employeeId)
  return {
    skin: SKIN_TONES[h % SKIN_TONES.length],
    hair: HAIR_COLORS[Math.floor(h / 7) % HAIR_COLORS.length],
    shirt: SHIRT_COLORS[Math.floor(h / 13) % SHIRT_COLORS.length],
    pants: PANTS_COLORS[Math.floor(h / 29) % PANTS_COLORS.length],
    shoes: SHOE_COLORS[Math.floor(h / 43) % SHOE_COLORS.length],
    hairStyle: Math.floor(h / 61) % 4,
  }
}

export type WalkPhase = 'seated' | 'to' | 'at' | 'back'
export interface WalkCycle { phase: WalkPhase; /** eased 0..1 progress of the current leg */ progress: number }

export const WALK_PERIOD_S = 34
export const MAX_WALKERS = 3

/**
 * Calm deterministic cycle for idle employees: sit a while, stroll to a
 * zone, linger there, stroll back. Offset by employee hash so the office
 * never moves in unison and some life is visible at any moment.
 */
export function walkCycle(employeeId: string, nowSeconds: number): WalkCycle {
  const offset = (hashEmployeeId(employeeId) % 1000) / 1000 * WALK_PERIOD_S
  const u = (((nowSeconds + offset) % WALK_PERIOD_S) + WALK_PERIOD_S) % WALK_PERIOD_S / WALK_PERIOD_S
  const ease = (p: number) => p * p * (3 - 2 * p)
  if (u < 0.3) return { phase: 'seated', progress: 0 }
  if (u < 0.46) return { phase: 'to', progress: ease((u - 0.3) / 0.16) }
  if (u < 0.72) return { phase: 'at', progress: (u - 0.46) / 0.26 }
  if (u < 0.88) return { phase: 'back', progress: ease((u - 0.72) / 0.16) }
  return { phase: 'seated', progress: 0 }
}

/** Point at eased progress p along a waypoint polyline (arc-length). */
export function pointAlongPath(
  points: Array<{ x: number; y: number }>, p: number,
): { x: number; y: number; dx: number; dy: number } {
  if (points.length === 0) return { x: 0, y: 0, dx: 0, dy: 1 }
  if (points.length === 1) return { ...points[0], dx: 0, dy: 1 }
  const lengths: number[] = []
  let total = 0
  for (let i = 1; i < points.length; i++) {
    const len = Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y)
    lengths.push(len); total += len
  }
  let target = Math.min(1, Math.max(0, p)) * total
  for (let i = 0; i < lengths.length; i++) {
    if (target <= lengths[i] || i === lengths.length - 1) {
      const t = lengths[i] === 0 ? 0 : Math.min(1, target / lengths[i])
      const a = points[i], b = points[i + 1]
      return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, dx: b.x - a.x, dy: b.y - a.y }
    }
    target -= lengths[i]
  }
  const last = points[points.length - 1]
  return { ...last, dx: 0, dy: 1 }
}
// ---- User-added decor catalog + office size presets ----
// The office ships clean (no decor). These are opt-in: the user picks a
// piece from the build catalog and places/moves/rotates/deletes it.
export interface DecorCatalogEntry {
  kind: DecorKind
  /** Arabic source label (i18n key). */
  label: string
  icon: string
  w: number
  h: number
  color: string
}
export const DECOR_CATALOG: DecorCatalogEntry[] = [
  { kind: 'plant', label: "نبتة", icon: '❀', w: 2, h: 2, color: '#22c55e' },
  { kind: 'sofa', label: "كنبة", icon: '▭', w: 5, h: 2, color: '#64748b' },
  { kind: 'table', label: "ترابيزة اجتماعات", icon: '⬭', w: 6, h: 3, color: '#d6c3a3' },
  { kind: 'rug', label: "سجادة", icon: '▨', w: 6, h: 4, color: '#93c5fd' },
  { kind: 'lamp', label: "لمبة أرضية", icon: '☀', w: 2, h: 2, color: '#f59e0b' },
  { kind: 'shelf', label: "مكتبة", icon: '▦', w: 4, h: 1, color: '#b07d4f' },
  { kind: 'board', label: "سبورة", icon: '▤', w: 4, h: 1, color: '#f8fafc' },
  { kind: 'chair', label: "كرسي", icon: '⌐', w: 2, h: 2, color: '#475569' },
]
export function decorCatalogEntry(kind: DecorKind): DecorCatalogEntry {
  return DECOR_CATALOG.find((e) => e.kind === kind) ?? DECOR_CATALOG[0]
}

export interface OfficeSizePreset { label: string; width: number; depth: number }
export const OFFICE_SIZE_PRESETS: OfficeSizePreset[] = [
  { label: "صغير", width: 24, depth: 16 },
  { label: "متوسط", width: 32, depth: 20 },
  { label: "كبير", width: 44, depth: 28 },
  { label: "واسع جدًا", width: 56, depth: 36 },
]
