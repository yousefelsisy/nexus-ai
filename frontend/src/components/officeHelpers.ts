import { officeSizeOf, syncMainRoom, OFFICE_MAX_WIDTH, OFFICE_MAX_DEPTH, type OfficeLayoutData, type RoomItem, type DeskItem, type ZoneItem, type DecorItem, type DecorKind, type PresenceItem, type WallItem, type DoorItem } from '../api/office'

export { syncMainRoom, mainRoomOf, isMainRoom, MAIN_ROOM_ID } from '../api/office'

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
): { type: 'room' | 'desk' | 'zone' | 'decor' | 'wall' | 'door'; item: RoomItem | DeskItem | ZoneItem | DecorItem | WallItem | DoorItem } | null {
  const desk = layout.desks.find((d) => d.id === selectedId)
  if (desk) return { type: 'desk', item: desk }
  const decor = (layout.decor ?? []).find((d) => d.id === selectedId)
  if (decor) return { type: 'decor', item: decor }
  const wall = (layout.walls ?? []).find((w) => w.id === selectedId)
  if (wall) return { type: 'wall', item: wall }
  const door = (layout.doors ?? []).find((d) => d.id === selectedId)
  if (door) return { type: 'door', item: door }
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

/* ---- Isometric 2D projection (same visual shape as the 3D office) ----
 * Grid cells (x right-down, y left-down) project to a diamond floor
 * with two back walls. Editing maths stays in cells; only rendering
 * and pointer mapping use the projection. */
export const ISO_TILE_X = 18
export const ISO_TILE_Y = 9
export const ISO_WALL_H = 92
export const ISO_PAD = 28

export interface IsoOrigin { x: number; y: number }

/** Origin (projection of cell 0,0) for a floor of the given depth. */
export function isoOriginFor(depth: number): IsoOrigin {
  return { x: depth * ISO_TILE_X + ISO_PAD, y: ISO_WALL_H + ISO_PAD }
}

export function isoProject(cx: number, cy: number, origin: IsoOrigin): { x: number; y: number } {
  return {
    x: origin.x + (cx - cy) * ISO_TILE_X,
    y: origin.y + (cx + cy) * ISO_TILE_Y,
  }
}

/** Inverse of isoProject: screen point (SVG units) -> fractional cells. */
export function isoUnproject(px: number, py: number, origin: IsoOrigin): { x: number; y: number } {
  const dx = (px - origin.x) / ISO_TILE_X
  const dy = (py - origin.y) / ISO_TILE_Y
  return { x: (dx + dy) / 2, y: (dy - dx) / 2 }
}

export function isoCanvasSize(
  widthCells: number, depthCells: number, origin: IsoOrigin,
): { width: number; height: number } {
  return {
    width: origin.x + widthCells * ISO_TILE_X + ISO_PAD,
    height: origin.y + (widthCells + depthCells) * ISO_TILE_Y + 56,
  }
}

/** SVG polygon points for a cell rectangle's floor diamond. */
export function isoRectPoints(
  x: number, y: number, w: number, h: number, origin: IsoOrigin, lift = 0,
): string {
  return [
    isoProject(x, y, origin), isoProject(x + w, y, origin),
    isoProject(x + w, y + h, origin), isoProject(x, y + h, origin),
  ].map((pt) => `${pt.x},${pt.y - lift}`).join(' ')
}

export function layoutToCanvasSize(layout: OfficeLayoutData): { width: number; height: number } {
  const size = officeSizeOf(layout)
  const bounds = contentBounds(layout)
  return {
    width: Math.max(size.width, bounds.width) * GRID_SIZE,
    height: Math.max(size.depth, bounds.depth) * GRID_SIZE,
  }
}

/** Grow the office floor (and the main room with it) so a placed/moved/
 *  resized item always fits: editing is unrestricted, the floor follows
 *  the content instead of blocking it. Capped only by the sane safety
 *  maximum; items beyond it still render (canvas covers content). */
export function growOfficeToFit(layout: OfficeLayoutData, rect: { x: number; y: number; w: number; h: number }): OfficeLayoutData {
  const size = officeSizeOf(layout)
  const width = Math.min(OFFICE_MAX_WIDTH, Math.max(size.width, rect.x + rect.w))
  const depth = Math.min(OFFICE_MAX_DEPTH, Math.max(size.depth, rect.y + rect.h))
  if (width === size.width && depth === size.depth) return layout
  return syncMainRoom({ ...layout, office_size: { width, depth } })
}

/** Smallest office that still contains every placed item (rooms excluded:
 *  the main room follows the office size). Shrinking clamps to this. */
export function contentBounds(layout: OfficeLayoutData): { width: number; depth: number } {
  let width = 0
  let depth = 0
  for (const item of [...layout.rooms, ...layout.desks, ...layout.zones, ...(layout.walls ?? []),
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
/* ---- Shared employee position geometry (grid cells) ----
 * 2D and 3D must show an employee in the SAME place: the seated spot,
 * the stroll target inside a zone, the aisle waypoint and the linger
 * wander are defined once here in cells; each view only converts cells
 * to its own units (SVG px / world metres). */

export interface CellPoint { x: number; y: number }

/** Where an employee sits at their desk (chair centre, front edge). */
export function seatedCell(desk: { x: number; y: number; w: number; h: number }): CellPoint {
  return { x: desk.x + desk.w / 2, y: desk.y + desk.h + 0.8 }
}

/** Slot position inside a zone for a strolling idle employee. */
export function strollTargetCell(
  zone: { x: number; y: number; w: number; h: number }, slot: number, slots: number,
): CellPoint {
  const frac = slots === 1 ? 0.5 : 0.22 + 0.56 * (slot / (slots - 1))
  return { x: zone.x + zone.w * frac, y: zone.y + Math.max(0.5, zone.h - 0.8) }
}

/** Aisle row (cell y) the stroll path runs along, in front of desks. */
export function strollAisleY(homeY: number, targetY: number): number {
  return Math.max(homeY + 1.4, targetY - 2.8)
}

/** Small linger wander offset (cells) while standing in a zone. */
export function strollWanderCell(employeeId: string, nowSeconds: number): CellPoint {
  const a = nowSeconds * 0.6 + hashEmployeeId(employeeId)
  return { x: Math.sin(a) * 0.25, y: Math.cos(a) * 0.12 }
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
  { label: "كبير الحجم", width: 44, depth: 28 },
  { label: "واسع جدًا", width: 56, depth: 36 },
]

// ---- Wall building: endpoint snapping, joining, gap-free rendering ----
// Walls/doors are grid-cell rects. A wall "joins" another segment when
// their cells are edge-adjacent at an endpoint (corner, T, or end-to-end
// collinear) — that is what closes a room with no gap and no overlap.
// Placement/dragging magnet-snaps a wall/door within 2 cells of a join
// onto the exact joining cell; collinear segments that end up adjacent
// or overlapping merge into one, so building never stacks duplicates.

export interface SegRect { id: string; x: number; y: number; w: number; h: number }

export function segOrientation(s: { w: number; h: number }): 'h' | 'v' {
  return s.w >= s.h ? 'h' : 'v'
}

function overlapCells(a: SegRect, b: SegRect): number {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  return w > 0 && h > 0 ? w * h : 0
}

/** True when segments a and b meet at an endpoint with no gap/overlap:
 *  end-to-end collinear, corner (end against the other's end cell side),
 *  or T (end against the other's side). Side-by-side parallel walls and
 *  overlapping/crossing segments do not count. */
export function segmentsJoin(a: SegRect, b: SegRect): boolean {
  if (overlapCells(a, b) > 0) return false
  const ao = segOrientation(a), bo = segOrientation(b)
  if (ao === bo) {
    // Collinear end-to-end (same line, touching ends).
    if (ao === 'h') return a.y === b.y && a.h === b.h && (a.x + a.w === b.x || b.x + b.w === a.x)
    return a.x === b.x && a.w === b.w && (a.y + a.h === b.y || b.y + b.h === a.y)
  }
  // Perpendicular: an end of one touches the side of the other.
  const hSeg = ao === 'h' ? a : b
  const vSeg = ao === 'h' ? b : a
  // Vertical end (top/bottom cell) against horizontal side, or the
  // horizontal end against the vertical side. The touching column/row
  // must lie within the other segment's span.
  const vEndTouch = (vSeg.y === hSeg.y + hSeg.h || vSeg.y + vSeg.h === hSeg.y) &&
    vSeg.x >= hSeg.x && vSeg.x < hSeg.x + hSeg.w
  const hEndTouch = (hSeg.x === vSeg.x + vSeg.w || hSeg.x + hSeg.w === vSeg.x) &&
    hSeg.y >= vSeg.y && hSeg.y < vSeg.y + vSeg.h
  return vEndTouch || hEndTouch
}

/** Magnet-snap a wall/door candidate (placement ghost, click, drag) to
 *  the nearest position within 2 cells that joins an existing segment.
 *  Already-joined, crossing (plus junction) and collinear-overlapping
 *  candidates are left exactly where the user put them. */
export function snapSegmentPlacement<T extends SegRect>(
  candidate: T, others: SegRect[],
): T {
  const pool = others.filter((o) => o.id !== candidate.id)
  if (!pool.length) return candidate
  const joined = pool.some((o) => segmentsJoin(candidate, o))
  if (joined) return candidate
  // A deliberate crossing (overlap interior to both) or collinear
  // overlap (merged on drop) must not be snapped away.
  for (const o of pool) {
    if (overlapCells(candidate, o) === 0) continue
    const collinear = segOrientation(candidate) === segOrientation(o) &&
      (segOrientation(candidate) === 'h' ? candidate.y === o.y : candidate.x === o.x)
    const crossInterior =
      candidate.x > o.x - candidate.w && candidate.x < o.x + o.w &&
      candidate.y > o.y - candidate.h && candidate.y < o.y + o.h &&
      !(candidate.x + candidate.w === o.x + o.w && candidate.y + candidate.h === o.y + o.h)
    const overlapAtEndOnly =
      (candidate.x + candidate.w === o.x + 1 || candidate.x === o.x + o.w - 1 ||
       candidate.y + candidate.h === o.y + 1 || candidate.y === o.y + o.h - 1)
    if (collinear || (crossInterior && !overlapAtEndOnly)) return candidate
  }
  let best: T | null = null
  let bestScore = -Infinity
  for (let dx = -2; dx <= 2; dx++) {
    for (let dy = -2; dy <= 2; dy++) {
      const dist = Math.abs(dx) + Math.abs(dy)
      if (dist === 0 || dist > 2) continue
      const moved = { ...candidate, x: candidate.x + dx, y: candidate.y + dy }
      if (moved.x < 0 || moved.y < 0) continue
      const joins = pool.filter((o) => segmentsJoin(moved, o)).length
      if (!joins) continue
      const overlaps = pool.reduce((n, o) => n + overlapCells(moved, o), 0)
      const score = joins * 10 - dist * 3 - overlaps * 6
      if (score > bestScore) { bestScore = score; best = moved }
    }
  }
  return best ?? candidate
}

/** Merge collinear walls that overlap or touch end-to-end into single
 *  segments (no stacked duplicates, no hairline gaps). The preferred
 *  id (the wall being placed/dragged) survives a merge. */
export function mergeCollinearWalls<T extends SegRect>(walls: T[], preferId?: string): T[] {
  const result = [...walls]
  let merged = true
  while (merged) {
    merged = false
    outer: for (let i = 0; i < result.length; i++) {
      for (let j = i + 1; j < result.length; j++) {
        const a = result[i], b = result[j]
        if (segOrientation(a) !== segOrientation(b)) continue
        const horiz = segOrientation(a) === 'h'
        const sameLine = horiz ? (a.y === b.y && a.h === b.h) : (a.x === b.x && a.w === b.w)
        if (!sameLine) continue
        const a0 = horiz ? a.x : a.y, a1 = a0 + (horiz ? a.w : a.h)
        const b0 = horiz ? b.x : b.y, b1 = b0 + (horiz ? b.w : b.h)
        if (a1 < b0 || b1 < a0) continue // a real gap: keep both
        const start = Math.min(a0, b0), end = Math.max(a1, b1)
        const keep = (preferId && (a.id === preferId || b.id === preferId))
          ? (a.id === preferId ? a : b) : a
        const combined = horiz
          ? { ...keep, x: start, w: end - start }
          : { ...keep, y: start, h: end - start }
        result.splice(j, 1)
        result[i] = combined
        merged = true
        break outer
      }
    }
  }
  return result
}

/** Snap a dragged wall endpoint (cell coordinate along the wall axis)
 *  to the exact joining coordinate of a nearby segment: corner column/
 *  row, T-junction approach, or end-to-end meeting point. */
export function snapWallEnd(
  wall: SegRect, end: 'start' | 'end', coord: number, others: SegRect[],
): number {
  const horiz = segOrientation(wall) === 'h'
  const targets: number[] = []
  for (const o of others) {
    if (o.id === wall.id) continue
    if (segOrientation(o) !== segOrientation(wall)) {
      // Perpendicular segment: corner = its line coordinate; T = the
      // cell just before its line (approaching from the wall's side).
      const line = horiz ? o.x : o.y
      const spansRow = horiz
        ? (wall.y >= o.y && wall.y < o.y + o.h)
        : (wall.x >= o.x && wall.x < o.x + o.w)
      const adjacentLine = horiz
        ? (o.y + o.h === wall.y || o.y === wall.y + wall.h)
        : (o.x + o.w === wall.x || o.x === wall.x + wall.w)
      if (adjacentLine) targets.push(line) // corner cell
      if (spansRow) targets.push(end === 'end' ? line - 1 : line + (horiz ? o.w : o.h))
    } else {
      // Collinear segment on the same line: meet it end-to-end.
      const sameLine = horiz ? o.y === wall.y : o.x === wall.x
      if (!sameLine) continue
      targets.push(end === 'end'
        ? (horiz ? o.x : o.y) - 1
        : (horiz ? o.x + o.w : o.y + o.h))
    }
  }
  if (targets.includes(coord)) return coord // already exactly joining
  let best = coord
  for (const target of targets) {
    if (Math.abs(target - coord) <= 1 &&
        (best === coord || Math.abs(target - coord) < Math.abs(best - coord))) best = target
  }
  return best
}

/** Pixel rect for a wall bar with joined ends: ends trim to the
 *  centreline of a corner segment and extend into a T segment, so
 *  corners/Ts render as one solid joint instead of a diagonal gap. */
export function wallRenderRect(
  wall: SegRect, others: SegRect[], thickness = 6, grid = GRID_SIZE,
): { x: number; y: number; w: number; h: number } {
  const t = thickness
  if (segOrientation(wall) === 'h') {
    let x1 = wall.x * grid
    let x2 = (wall.x + wall.w) * grid
    const y = wall.y * grid + (wall.h * grid - t) / 2
    for (const o of others) {
      if (o.id === wall.id || segOrientation(o) !== 'v') continue
      const centre = o.x * grid + grid / 2
      const cornerCol = o.x === wall.x || o.x === wall.x + wall.w - 1
      const adjacentRow = o.y + o.h === wall.y || o.y === wall.y + wall.h
      const spansRow = wall.y >= o.y && wall.y < o.y + o.h
      if (cornerCol && (adjacentRow || spansRow)) {
        if (o.x === wall.x) x1 = Math.max(x1, centre - t / 2)
        else x2 = Math.min(x2, centre + t / 2)
      } else if (spansRow && o.x === wall.x - 1) x1 = Math.min(x1, centre - t / 2)
      else if (spansRow && o.x === wall.x + wall.w) x2 = Math.max(x2, centre + t / 2)
    }
    return { x: x1, y, w: Math.max(t, x2 - x1), h: t }
  }
  let y1 = wall.y * grid
  let y2 = (wall.y + wall.h) * grid
  const x = wall.x * grid + (wall.w * grid - t) / 2
  for (const o of others) {
    if (o.id === wall.id || segOrientation(o) !== 'h') continue
    const centre = o.y * grid + grid / 2
    const cornerRow = o.y === wall.y || o.y === wall.y + wall.h - 1
    const adjacentCol = o.x + o.w === wall.x || o.x === wall.x + wall.w
    const spansCol = wall.x >= o.x && wall.x < o.x + o.w
    if (cornerRow && (adjacentCol || spansCol)) {
      if (o.y === wall.y) y1 = Math.max(y1, centre - t / 2)
      else y2 = Math.min(y2, centre + t / 2)
    } else if (spansCol && o.y === wall.y - 1) y1 = Math.min(y1, centre - t / 2)
    else if (spansCol && o.y === wall.y + wall.h) y2 = Math.max(y2, centre + t / 2)
  }
  return { x, y: y1, w: t, h: Math.max(t, y2 - y1) }
}

/** Pixel rect for a door: orientation follows its footprint, or the
 *  wall line it sits in for a 1x1 door, so it fills the opening. */
export function doorRenderRect(
  door: SegRect, walls: SegRect[], thickness = 9, grid = GRID_SIZE,
): { x: number; y: number; w: number; h: number; horizontal: boolean } {
  let horizontal = door.w > door.h
  if (door.w === door.h) {
    const inHLine = walls.some((w) => segOrientation(w) === 'h' && w.y === door.y &&
      (w.x + w.w === door.x || door.x + door.w === w.x))
    const inVLine = walls.some((w) => segOrientation(w) === 'v' && w.x === door.x &&
      (w.y + w.h === door.y || door.y + door.h === w.y))
    horizontal = inHLine && !inVLine
  }
  if (horizontal) {
    return {
      x: door.x * grid, y: door.y * grid + (door.h * grid - thickness) / 2,
      w: door.w * grid, h: thickness, horizontal,
    }
  }
  return {
    x: door.x * grid + (door.w * grid - thickness) / 2, y: door.y * grid,
    w: thickness, h: door.h * grid, horizontal,
  }
}
