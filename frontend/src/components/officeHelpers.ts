import type { OfficeLayoutData, RoomItem, DeskItem, ZoneItem, PresenceItem } from '../api/office'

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
): { type: 'room' | 'desk' | 'zone'; item: RoomItem | DeskItem | ZoneItem } | null {
  const room = layout.rooms.find((r) => r.id === selectedId)
  if (room) return { type: 'room', item: room }
  const desk = layout.desks.find((d) => d.id === selectedId)
  if (desk) return { type: 'desk', item: desk }
  const zone = layout.zones.find((z) => z.id === selectedId)
  if (zone) return { type: 'zone', item: zone }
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
  let maxX = 0
  let maxY = 0
  for (const room of layout.rooms) {
    maxX = Math.max(maxX, room.x + room.w)
    maxY = Math.max(maxY, room.y + room.h)
  }
  for (const desk of layout.desks) {
    maxX = Math.max(maxX, desk.x + desk.w)
    maxY = Math.max(maxY, desk.y + desk.h)
  }
  for (const zone of layout.zones) {
    maxX = Math.max(maxX, zone.x + zone.w)
    maxY = Math.max(maxY, zone.y + zone.h)
  }
  return { width: Math.max(maxX, 24) * GRID_SIZE, height: Math.max(maxY, 16) * GRID_SIZE }
}

export function deskHasEmployee(desk: DeskItem): boolean {
  return !!desk.employee_id
}