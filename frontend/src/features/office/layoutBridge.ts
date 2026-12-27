import { brightenTheme, DEFAULT_THEME, officeSizeOf, mainRoomOf, MAIN_ROOM_ID, type OfficeLayoutData, type DeskItem, type PresenceItem, type OfficeTheme, type DecorKind } from '../../api/office'
import { seatedCell } from '../../components/officeHelpers'
import { detectRooms } from './rooms'
export type { OfficeLayoutData }

/** Metres per layout grid unit. A 3x2 desk is 1.26x0.84 m — sized to a
 * monitor+keyboard+mouse — and the 22x14 starter room is a cozy 9.2x5.9 m
 * instead of a 28 m hall with tiny characters. */
export const WORLD_SCALE = 0.42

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

/**
 * Graphics quality is fixed at the highest preset automatically; there
 * is no quality selector and no FPS cap. (The old per-quality FPS caps
 * — 24/40/60 — made FPS *rise* with quality, the inverse of the real
 * GPU cost; rendering now runs at the display refresh rate and the
 * FPS meter reports the true cost of the highest settings.)
 * low/medium remain only as scene-builder variants for tests.
 */
export const FIXED_QUALITY: QualityPreset = 'high'

export const QUALITY_PRESETS: Record<QualityPreset, QualitySettings> = {
  low: { pixelRatioCap: 0.85, shadows: false, labelDistance: 20, antialias: false },
  medium: { pixelRatioCap: 1.25, shadows: true, labelDistance: 26, antialias: false },
  high: { pixelRatioCap: 2, shadows: true, labelDistance: 34, antialias: true },
}

export function gridRectToWorld(rect: { x: number; y: number; w: number; h: number }): WorldRect {
  return {
    centerX: (rect.x + rect.w / 2) * WORLD_SCALE,
    centerZ: (rect.y + rect.h / 2) * WORLD_SCALE,
    width: rect.w * WORLD_SCALE,
    depth: rect.h * WORLD_SCALE,
  }
}

export function layoutBounds(layout: OfficeLayoutData): LayoutBounds {
  // The user-chosen office size is the floor: camera framing and the 3D
  // room follow it exactly, so enlarging the office really enlarges it.
  const size = officeSizeOf(layout)
  return {
    width: size.width * WORLD_SCALE,
    depth: size.depth * WORLD_SCALE,
    centerX: (size.width / 2) * WORLD_SCALE,
    centerZ: (size.depth / 2) * WORLD_SCALE,
  }
}

export function deskAvatarPosition(desk: DeskItem): AvatarPosition {
  // Same seated cell the 2D view uses (seatedCell), in world metres.
  const cell = seatedCell(desk)
  return { x: cell.x * WORLD_SCALE, z: cell.y * WORLD_SCALE }
}

/** World point on the office floor -> fractional layout cells.
 *  Inverse of the grid->world mapping (x->x, y->z, WORLD_SCALE). */
export function worldPointToCellFloat(point: { x: number; z: number }): { x: number; y: number } {
  return { x: point.x / WORLD_SCALE, y: point.z / WORLD_SCALE }
}

export type OfficeItemType = 'room' | 'desk' | 'zone' | 'wall' | 'door' | 'decor'

/** Grid rect of one layout item (for selection highlight / picking). */
export function itemRectOf(
  layout: OfficeLayoutData, type: OfficeItemType, id: string,
): { x: number; y: number; w: number; h: number } | null {
  const pools: Record<OfficeItemType, Array<{ id: string; x: number; y: number; w: number; h: number }>> = {
    room: layout.rooms, desk: layout.desks, zone: layout.zones,
    wall: layout.walls ?? [], door: layout.doors ?? [], decor: layout.decor ?? [],
  }
  const item = pools[type].find((i) => i.id === id)
  return item ? { x: item.x, y: item.y, w: item.w, h: item.h } : null
}

export interface CameraFrame {
  position: { x: number; y: number; z: number }
  target: { x: number; y: number; z: number }
  maxDistance: number
  span: number
}

/**
 * Camera framing that fits the whole office floor for a container
 * aspect ratio. Used on mount, on preset switch, and whenever the
 * office is resized while in 3D, so the floor is never left cropped
 * or off-centre after a resize made in either view.
 */
export function cameraFrameForBounds(
  bounds: LayoutBounds, aspect: number, preset: 'iso' | 'top',
): CameraFrame {
  const span = Math.max(bounds.width, bounds.depth)
  const vFov = (40 * Math.PI) / 180
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * Math.max(aspect, 0.2))
  const fitDistance = Math.max(
    (bounds.width / 2 + 0.7) / Math.tan(hFov / 2),
    (bounds.depth / 2 + 1.1) / Math.tan(vFov / 2),
  ) * 1.12
  const position = preset === 'top'
    ? { x: bounds.centerX, y: fitDistance * 1.35, z: bounds.centerZ + 0.01 }
    : {
        x: bounds.centerX + fitDistance * 0.62,
        y: fitDistance * 0.72,
        z: bounds.centerZ + fitDistance * 0.62,
      }
  return {
    position,
    target: { x: bounds.centerX, y: 0.35, z: bounds.centerZ },
    maxDistance: span * 3,
    span,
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
  deskId: string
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

export interface SceneWall { id: string; centerX: number; centerZ: number; width: number; depth: number }
export interface SceneDecor {
  id: string; kind: DecorKind; centerX: number; centerZ: number
  width: number; depth: number; color?: string
}
export interface SceneDetectedRoom { id: string; name: string; centerX: number; centerZ: number; width: number; depth: number }

export interface SceneState {
  rooms: SceneRoom[]
  zones: SceneZone[]
  desks: SceneDesk[]
  avatars: SceneAvatar[]
  theme?: OfficeTheme
  walls?: SceneWall[]
  doors?: SceneWall[]
  detectedRooms?: SceneDetectedRoom[]
  decor?: SceneDecor[]
}

/** Office palette for the app theme: default (bright daylight) colours
 *  become a night-office palette in dark mode; user-picked colours are
 *  respected in both themes. */
export function officeThemeFor(layout: OfficeLayoutData, dark: boolean): OfficeTheme {
  const theme = brightenTheme(layout.theme)
  if (!dark) return theme
  return {
    floor_color: theme.floor_color === DEFAULT_THEME.floor_color ? '#3a2f22' : theme.floor_color,
    wall_color: theme.wall_color === DEFAULT_THEME.wall_color ? '#4a3d2c' : theme.wall_color,
    desk_color: theme.desk_color === DEFAULT_THEME.desk_color ? '#57493a' : theme.desk_color,
  }
}

export function buildSceneState(
  layout: OfficeLayoutData, presenceMap: Map<string, PresenceItem>, dark = false,
): SceneState {
  const size = officeSizeOf(layout)
  // The floor is always exactly office_size (same as the 2D floor),
  // whether or not a main-room item exists in the layout. The main
  // room (canonical id, or a legacy origin room) renders as that floor;
  // every other room renders at its own rect, exactly as in 2D.
  const main = mainRoomOf(layout)
  const floorRoom = {
    id: MAIN_ROOM_ID, name: main?.name ?? '', x: 0, y: 0,
    w: size.width, h: size.depth, color: main?.color,
  }
  const sourceRooms = [floorRoom, ...layout.rooms.filter((room) => room.id !== main?.id)]
  const rooms: SceneRoom[] = sourceRooms.map((room) => {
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
      deskId: desk.id,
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

  const seg = (w: { id: string; x: number; y: number; w: number; h: number }): SceneWall => {
    const world = gridRectToWorld(w)
    return { id: w.id, centerX: world.centerX, centerZ: world.centerZ, width: world.width, depth: world.depth }
  }
  return {
    rooms, zones, desks, avatars,
    theme: officeThemeFor(layout, dark),
    walls: (layout.walls ?? []).map(seg),
    doors: (layout.doors ?? []).map(seg),
    decor: (layout.decor ?? []).map((d) => ({ ...seg(d), kind: d.kind, color: d.color })),
    detectedRooms: detectRooms(layout).map(r => ({ ...seg(r), name: r.name })),
  }
}