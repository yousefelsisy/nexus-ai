import type { OfficeLayoutData, DeskItem, RoomItem, ZoneItem, PresenceItem } from '../../api/office'
export type { OfficeLayoutData }

export const WORLD_SCALE = 1

export interface WorldRect {
  centerX: number
  centerZ: number
  width: number
  depth: number
}

export interface LayoutBounds {
  width: number
  depth: number
  centerX: number
  centerZ: number
}

export interface AvatarPosition {
  x: number
  z: number
}

export type QualityPreset = 'low' | 'medium' | 'high'

export interface QualitySettings {
  pixelRatioCap: number
  shadows: boolean
  labelDistance: number
  antialias: boolean
}

export const QUALITY_PRESETS: Record<QualityPreset, QualitySettings> = {
  low: { pixelRatioCap: 1, shadows: false, labelDistance: 70, antialias: false },
  medium: { pixelRatioCap: 1.5, shadows: true, labelDistance: 90, antialias: true },
  high: { pixelRatioCap: 2, shadows: true, labelDistance: 120, antialias: true },
}

export function gridRectToWorld(rect: { x: number; y: number; w: number; h: number }): WorldRect {
  return {
    centerX: rect.x + rect.w / 2,
    centerZ: rect.y + rect.h / 2,
    width: rect.w,
    depth: rect.h,
  }
}

export function layoutBounds(layout: OfficeLayoutData): LayoutBounds {
  let minX = Infinity
  let minZ = Infinity
  let maxX = -Infinity
  let maxZ = -Infinity

  const items = [...layout.rooms, ...layout.desks, ...layout.zones]

  if (items.length === 0) {
    return { width: 24, depth: 16, centerX: 12, centerZ: 8 }
  }

  for (const item of items) {
    minX = Math.min(minX, item.x)
    minZ = Math.min(minZ, item.y)
    maxX = Math.max(maxX, item.x + item.w)
    maxZ = Math.max(maxZ, item.y + item.h)
  }

  const width = Math.max(maxX - minX, 24)
  const depth = Math.max(maxZ - minZ, 16)

  return {
    width,
    depth,
    centerX: minX + width / 2,
    centerZ: minZ + depth / 2,
  }
}

export function deskAvatarPosition(desk: DeskItem): AvatarPosition {
  return {
    x: desk.x + desk.w / 2,
    z: desk.y + desk.h + 0.9,
  }
}

export function presenceColorHex(status: PresenceItem['status']): string {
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

export function labelVisible(distance: number, preset: QualityPreset, selected: boolean): boolean {
  if (selected) return true
  return distance <= QUALITY_PRESETS[preset].labelDistance
}

export interface LabelItem {
  id: string
  x: number
  z: number
}

export interface CameraPos {
  x: number
  z: number
}

export function labelsToShow(
  items: LabelItem[],
  camera: CameraPos,
  preset: QualityPreset,
  selectedId: string | null,
  minSpacing: number
): string[] {
  const sorted = [...items].sort((a, b) => {
    const distA = Math.hypot(a.x - camera.x, a.z - camera.z)
    const distB = Math.hypot(b.x - camera.x, b.z - camera.z)
    return distA - distB
  })

  const shown: LabelItem[] = []
  const shownIds: string[] = []

  for (const item of sorted) {
    const distance = Math.hypot(item.x - camera.x, item.z - camera.z)
    const isSelected = item.id === selectedId

    if (!labelVisible(distance, preset, isSelected)) continue

    let tooClose = false
    for (const shownItem of shown) {
      const spacing = Math.hypot(item.x - shownItem.x, item.z - shownItem.z)
      if (spacing < minSpacing) {
        tooClose = true
        break
      }
    }

    if (!tooClose) {
      shown.push(item)
      shownIds.push(item.id)
    }
  }

  return shownIds
}

export function estimateTriangles(layout: OfficeLayoutData, employeeCount: number): number {
  const roomTris = layout.rooms.length * 24
  const deskTris = layout.desks.length * 40
  const zoneTris = layout.zones.length * 12
  const avatarTris = employeeCount * 400
  return roomTris + deskTris + zoneTris + avatarTris
}

export function nextQuality(current: QualityPreset, fps: number): QualityPreset {
  if (fps < 24) {
    if (current === 'high') return 'medium'
    if (current === 'medium') return 'low'
    return 'low'
  }
  return current
}

export interface SceneRoom {
  id: string
  name: string
  centerX: number
  centerZ: number
  width: number
  depth: number
  color?: string
}

export interface SceneZone {
  id: string
  name: string
  centerX: number
  centerZ: number
  width: number
  depth: number
  color?: string
}

export interface SceneDesk {
  id: string
  label: string
  centerX: number
  centerZ: number
  width: number
  depth: number
  roomId?: string
  employeeId?: string | null
  employeeName?: string | null
}

export interface SceneAvatar {
  employeeId: string
  name: string
  title: string
  status: PresenceItem['status']
  statusText: string
  modelName: string | undefined
  currentTaskTitle: string | undefined
  x: number
  z: number
  color: string
}

export interface SceneState {
  rooms: SceneRoom[]
  zones: SceneZone[]
  desks: SceneDesk[]
  avatars: SceneAvatar[]
}

export function buildSceneState(layout: OfficeLayoutData, presenceMap: Map<string, PresenceItem>): SceneState {
  const rooms: SceneRoom[] = layout.rooms.map((room) => {
    const world = gridRectToWorld(room)
    return {
      id: room.id,
      name: room.name,
      centerX: world.centerX,
      centerZ: world.centerZ,
      width: world.width,
      depth: world.depth,
      color: room.color,
    }
  })

  const zones: SceneZone[] = layout.zones.map((zone) => {
    const world = gridRectToWorld(zone)
    return {
      id: zone.id,
      name: zone.name,
      centerX: world.centerX,
      centerZ: world.centerZ,
      width: world.width,
      depth: world.depth,
      color: zone.color,
    }
  })

  const desks: SceneDesk[] = layout.desks.map((desk) => {
    const world = gridRectToWorld(desk)
    return {
      id: desk.id,
      label: desk.label,
      centerX: world.centerX,
      centerZ: world.centerZ,
      width: world.width,
      depth: world.depth,
      roomId: desk.room_id,
      employeeId: desk.employee_id ?? null,
      employeeName: null,
    }
  })

  const avatars: SceneAvatar[] = []

  for (const desk of layout.desks) {
    if (!desk.employee_id) continue

    const presence = presenceMap.get(desk.employee_id)
    const pos = deskAvatarPosition(desk)

    const status = presence?.status ?? 'idle'
    const statusText = presence?.status_text ?? ''
    const modelName = presence?.model_name ?? undefined
    const currentTaskTitle = presence?.current_task?.title

    avatars.push({
      employeeId: desk.employee_id,
      name: presence?.name ?? '',
      title: presence?.title ?? '',
      status,
      statusText,
      modelName,
      currentTaskTitle,
      x: pos.x,
      z: pos.z,
      color: presenceColorHex(status),
    })
  }

  return { rooms, zones, desks, avatars }
}