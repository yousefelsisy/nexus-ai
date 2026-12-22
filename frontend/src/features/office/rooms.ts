import type { OfficeLayoutData, DeskItem } from '../../api/office'

export interface DetectedRoom {
  id: string
  name: string
  x: number; y: number; w: number; h: number
  cells: Set<string>
  desks: DeskItem[]
  headEmployeeId?: string | null
}

const key = (x: number, y: number) => `${x},${y}`

/**
 * Auto-detect enclosed rooms: flood-fill free grid cells from outside the
 * layout bounds; free components the outside flood cannot reach are rooms
 * enclosed by walls. Door cells are passable for people but still bound a
 * room (a door in a wall does not dissolve the room), so doors count as
 * boundary cells for detection and are rendered as openings.
 */
export function detectRooms(layout: OfficeLayoutData): DetectedRoom[] {
  const walls = layout.walls ?? []
  if (!walls.length) return []
  const blocked = new Set<string>()
  for (const seg of [...walls, ...(layout.doors ?? [])])
    for (let x = seg.x; x < seg.x + seg.w; x++)
      for (let y = seg.y; y < seg.y + seg.h; y++) blocked.add(key(x, y))

  const items = [...layout.rooms, ...layout.desks, ...walls]
  if (!items.length) return []
  const minX = Math.min(...items.map(i => i.x)) - 1
  const minY = Math.min(...items.map(i => i.y)) - 1
  const maxX = Math.max(...items.map(i => i.x + i.w)) + 1
  const maxY = Math.max(...items.map(i => i.y + i.h)) + 1

  const seen = new Set<string>()
  const flood = (sx: number, sy: number) => {
    const cells = new Set<string>()
    const stack: Array<[number, number]> = [[sx, sy]]
    while (stack.length) {
      const [x, y] = stack.pop()!
      const k = key(x, y)
      if (seen.has(k) || blocked.has(k) || x < minX || y < minY || x >= maxX || y >= maxY) continue
      seen.add(k); cells.add(k)
      stack.push([x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1])
    }
    return cells
  }

  flood(minX, minY) // outside
  const rooms: DetectedRoom[] = []
  for (let y = minY; y < maxY; y++) for (let x = minX; x < maxX; x++) {
    const k = key(x, y)
    if (seen.has(k) || blocked.has(k)) continue
    const cells = flood(x, y)
    if (cells.size < 4) continue // sliver, not a room
    const xs = [...cells].map(c => +c.split(',')[0])
    const ys = [...cells].map(c => +c.split(',')[1])
    const bx = Math.min(...xs), by = Math.min(...ys)
    const bw = Math.max(...xs) - bx + 1, bh = Math.max(...ys) - by + 1
    const meta = (layout.detected_rooms ?? []).find(m =>
      Math.abs(m.x - bx) <= 1 && Math.abs(m.y - by) <= 1 &&
      Math.abs(m.w - bw) <= 2 && Math.abs(m.h - bh) <= 2)
    const desks = layout.desks.filter(d => {
      const cx = Math.floor(d.x + d.w / 2), cy = Math.floor(d.y + d.h / 2)
      return cells.has(key(cx, cy)) || cells.has(key(d.x, d.y))
    })
    rooms.push({
      id: meta?.id ?? `detected-${bx}-${by}-${bw}-${bh}`,
      name: meta?.name ?? '',
      x: bx, y: by, w: bw, h: bh, cells, desks,
      headEmployeeId: meta?.head_employee_id ?? null,
    })
  }
  return rooms.sort((a, b) => a.y - b.y || a.x - b.x)
}
