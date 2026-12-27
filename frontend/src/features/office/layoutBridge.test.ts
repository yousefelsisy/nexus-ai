import { describe, it, expect } from 'vitest'
import {
  WORLD_SCALE,
  gridRectToWorld,
  layoutBounds,
  deskAvatarPosition,
  presenceColorHex,
  QUALITY_PRESETS,
  labelVisible,
  labelsToShow,
  estimateTriangles,
  FIXED_QUALITY,
  buildSceneState,
  officeThemeFor,
  cameraFrameForBounds,
  itemRectOf,
  worldPointToCellFloat,
  type QualityPreset,
  type OfficeLayoutData,
} from './layoutBridge'

const makeLayout = (overrides: Partial<OfficeLayoutData> = {}): OfficeLayoutData => ({
  schema_version: 1,
  rooms: [
    { id: 'room1', name: 'Office', x: 0, y: 0, w: 10, h: 8, color: '#ff0000' },
    { id: 'room2', name: 'Meeting', x: 12, y: 2, w: 6, h: 6, color: '#00ff00' },
  ],
  desks: [
    { id: 'desk1', label: 'A1', x: 1, y: 1, w: 3, h: 2, room_id: 'room1', employee_id: 'emp1' },
    { id: 'desk2', label: 'A2', x: 5, y: 1, w: 3, h: 2, room_id: 'room1', employee_id: 'emp2' },
    { id: 'desk3', label: 'B1', x: 13, y: 3, w: 3, h: 2, room_id: 'room2' },
  ],
  zones: [
    { id: 'zone1', name: 'Break', x: 20, y: 0, w: 4, h: 4, color: '#0000ff' },
  ],
  ...overrides,
})

describe('layoutBridge', () => {
  describe('WORLD_SCALE', () => {
    it('is compact metres per grid unit', () => {
      expect(WORLD_SCALE).toBe(0.42)
    })
  })

  describe('gridRectToWorld', () => {
    it('converts 2D grid rect to 3D world rect (y->z)', () => {
      const result = gridRectToWorld({ x: 2, y: 4, w: 6, h: 3 })
      expect(result.centerX).toBeCloseTo(2.1)
      expect(result.centerZ).toBeCloseTo(2.31)
      expect(result.width).toBeCloseTo(2.52)
      expect(result.depth).toBeCloseTo(1.26)
    })
  })

  describe('layoutBounds', () => {
    it('follows the user-chosen office size', () => {
      const layout = makeLayout({ office_size: { width: 44, depth: 28 } })
      const bounds = layoutBounds(layout)
      expect(bounds.width).toBeCloseTo(44 * 0.42)
      expect(bounds.depth).toBeCloseTo(28 * 0.42)
      expect(bounds.centerX).toBeCloseTo(22 * 0.42)
      expect(bounds.centerZ).toBeCloseTo(14 * 0.42)
    })

    it('legacy layouts derive a roomier size from content', () => {
      const bounds = layoutBounds(makeLayout())
      expect(bounds.width).toBeCloseTo(28 * 0.42)
      expect(bounds.depth).toBeCloseTo(18 * 0.42)
    })

    it('empty layout still gets the roomy minimum office', () => {
      const bounds = layoutBounds(makeLayout({ rooms: [], desks: [], zones: [] }))
      expect(bounds.width).toBeCloseTo(28 * 0.42)
      expect(bounds.depth).toBeCloseTo(18 * 0.42)
    })
  })

  describe('deskAvatarPosition', () => {
    it('returns position seated behind desk center with z offset', () => {
      const desk = { id: 'd1', label: 'D1', x: 2, y: 3, w: 4, h: 3, room_id: 'r1', employee_id: 'e1' }
      const pos = deskAvatarPosition(desk)
      expect(pos.x).toBeCloseTo(1.68)
      expect(pos.z).toBeCloseTo((6 + 0.8) * 0.42) // seatedCell: desk front + 0.8 cells, same as 2D
    })
  })

  describe('presenceColorHex', () => {
    it('matches officeHelpers getPresenceColor colors', () => {
      expect(presenceColorHex('working')).toBe('#22c55e')
      expect(presenceColorHex('waiting_approval')).toBe('#f59e0b')
      expect(presenceColorHex('waiting_input')).toBe('#3b82f6')
      expect(presenceColorHex('blocked')).toBe('#ef4444')
      expect(presenceColorHex('paused')).toBe('#64748b')
      expect(presenceColorHex('idle')).toBe('#9ca3af')
      expect(presenceColorHex('unknown' as any)).toBe('#9ca3af')
    })
  })

  describe('QUALITY_PRESETS', () => {
    it('has correct low preset', () => {
      expect(QUALITY_PRESETS.low).toEqual({ pixelRatioCap: 0.85, shadows: false, labelDistance: 20, antialias: false })
    })
    it('has correct medium preset', () => {
      expect(QUALITY_PRESETS.medium).toEqual({ pixelRatioCap: 1.25, shadows: true, labelDistance: 26, antialias: false })
    })
    it('has correct high preset', () => {
      expect(QUALITY_PRESETS.high).toEqual({ pixelRatioCap: 2, shadows: true, labelDistance: 34, antialias: true })
    })
  })

  describe('labelVisible', () => {
    it('returns true for selected regardless of distance', () => {
      expect(labelVisible(100, 'low', true)).toBe(true)
      expect(labelVisible(100, 'medium', true)).toBe(true)
      expect(labelVisible(100, 'high', true)).toBe(true)
    })

    it('respects labelDistance for non-selected', () => {
      expect(labelVisible(10, 'low', false)).toBe(true)
      expect(labelVisible(24, 'low', false)).toBe(false)
      expect(labelVisible(24, 'medium', false)).toBe(true)
      expect(labelVisible(30, 'medium', false)).toBe(false)
      expect(labelVisible(30, 'high', false)).toBe(true)
      expect(labelVisible(40, 'high', false)).toBe(false)
    })
  })

  describe('labelsToShow', () => {
    it('shows nearest labels first', () => {
      const items = [
        { id: 'a', x: 0, z: 0 },
        { id: 'b', x: 10, z: 0 },
        { id: 'c', x: 100, z: 0 },
      ]
      const camera = { x: 0, z: 0 }
      const result = labelsToShow(items, camera, 'high', null, 5)
      expect(result[0]).toBe('a')
      expect(result[1]).toBe('b')
    })

    it('always shows selected label', () => {
      const items = [
        { id: 'a', x: 0, z: 0 },
        { id: 'b', x: 100, z: 0 },
      ]
      const camera = { x: 0, z: 0 }
      const result = labelsToShow(items, camera, 'low', 'b', 5)
      expect(result).toContain('b')
    })

    it('enforces minSpacing to prevent overlap', () => {
      const items = [
        { id: 'a', x: 0, z: 0 },
        { id: 'b', x: 1, z: 0 },
        { id: 'c', x: 10, z: 0 },
      ]
      const camera = { x: 0, z: 0 }
      const result = labelsToShow(items, camera, 'high', null, 5)
      expect(result).toEqual(['a', 'c'])
    })

    it('respects labelDistance for non-selected', () => {
      const items = [
        { id: 'a', x: 0, z: 0 },
        { id: 'b', x: 90, z: 0 },
      ]
      const camera = { x: 0, z: 0 }
      const result = labelsToShow(items, camera, 'low', null, 5)
      expect(result).toEqual(['a'])
    })
  })

  describe('estimateTriangles', () => {
    it('stays under 50000 for starter layout', () => {
      const layout = makeLayout()
      const tris = estimateTriangles(layout, 2)
      expect(tris).toBeLessThan(50000)
    })

    it('scales with rooms, desks, zones, employees', () => {
      const layout = makeLayout()
      const tris1 = estimateTriangles(layout, 0)
      const tris2 = estimateTriangles(layout, 10)
      expect(tris2).toBeGreaterThan(tris1)
    })
  })

  describe('fixed quality', () => {
    it('is always the highest preset, with no FPS cap in any preset', () => {
      expect(FIXED_QUALITY).toBe('high')
      for (const preset of Object.values(QUALITY_PRESETS)) {
        expect(preset).not.toHaveProperty('fpsCap')
      }
    })
  })

  describe('buildSceneState', () => {
    it('builds rooms with world coordinates', () => {
      const layout = makeLayout()
      const presenceMap = new Map<string, any>()
      const state = buildSceneState(layout, presenceMap)
      expect(state.rooms).toHaveLength(2)
      expect(state.rooms[0].centerX).toBeCloseTo(14 * 0.42); expect(state.rooms[0].width).toBeCloseTo(28 * 0.42) // main room follows office size
    })

    it('builds zones with world coordinates', () => {
      const layout = makeLayout()
      const presenceMap = new Map<string, any>()
      const state = buildSceneState(layout, presenceMap)
      expect(state.zones).toHaveLength(1)
      expect(state.zones[0].centerX).toBeCloseTo(9.24); expect(state.zones[0].width).toBeCloseTo(1.68)
    })

    it('builds desks with employeeId and employeeName null initially', () => {
      const layout = makeLayout()
      const presenceMap = new Map<string, any>()
      const state = buildSceneState(layout, presenceMap)
      expect(state.desks).toHaveLength(3)
      expect(state.desks[0].employeeId).toBe('emp1')
      expect(state.desks[0].employeeName).toBeNull()
      expect(state.desks[2].employeeId).toBeNull()
    })

    it('creates avatars only for desks with employee_id in presenceMap OR desk.employee_id', () => {
      const layout = makeLayout()
      const presenceMap = new Map<string, any>()
      presenceMap.set('emp1', { status: 'working', name: 'Alice', title: 'Dev', status_text: 'coding', model_name: 'model1', current_task: { title: 'Task 1' } })
      // emp2 is on desk2 but not in presenceMap -> fallback idle
      // desk3 has no employee_id -> no avatar

      const state = buildSceneState(layout, presenceMap)
      expect(state.avatars).toHaveLength(2)

      const a1 = state.avatars.find(a => a.employeeId === 'emp1')!
      expect(a1.name).toBe('Alice')
      expect(a1.status).toBe('working')
      expect(a1.color).toBe('#22c55e')
      expect(a1.currentTaskTitle).toBe('Task 1')

      const a2 = state.avatars.find(a => a.employeeId === 'emp2')!
      expect(a2.name).toBe('')
      expect(a2.status).toBe('idle')
      expect(a2.color).toBe('#9ca3af')
    })

    it('carries user-placed decor into the scene (none by default)', () => {
      const empty = buildSceneState(makeLayout(), new Map())
      expect(empty.decor).toEqual([])
      const layout = makeLayout({
        office_size: { width: 44, depth: 28 },
        decor: [{ id: 'decor1', kind: 'sofa', x: 2, y: 3, w: 5, h: 2, color: '#64748b' }],
      })
      const state = buildSceneState(layout, new Map())
      expect(state.decor).toHaveLength(1)
      expect(state.decor![0]).toMatchObject({ id: 'decor1', kind: 'sofa', color: '#64748b' })
      expect(state.decor![0].width).toBeCloseTo(5 * 0.42)
      expect(state.rooms[0].width).toBeCloseTo(44 * 0.42)
    })

    it('uses desk position for avatar x,z', () => {
      const layout = makeLayout()
      const presenceMap = new Map<string, any>()
      presenceMap.set('emp1', { status: 'working', name: 'Alice', title: 'Dev', status_text: '', model_name: null, current_task: null })

      const state = buildSceneState(layout, presenceMap)
      const avatar = state.avatars[0]
      expect(avatar.x).toBeCloseTo(2.5 * 0.42)
      expect(avatar.z).toBeCloseTo((3 + 0.8) * 0.42)
      expect(avatar.deskId).toBe('desk1')
    })
  })

  it('officeThemeFor: dark palette for defaults, custom colours respected', () => {
    const layout = makeLayout()
    expect(officeThemeFor(layout, false).desk_color).toBe('#ffffff')
    const dark = officeThemeFor(layout, true)
    expect(dark.desk_color).not.toBe('#ffffff')
    expect(dark.floor_color).not.toBe('#ecd9b8')
    const custom = makeLayout({ theme: { floor_color: '#123456', wall_color: '#654321', desk_color: '#abcdef' } })
    expect(officeThemeFor(custom, true)).toEqual(
      { floor_color: '#123456', wall_color: '#654321', desk_color: '#abcdef' })
    expect(buildSceneState(layout, new Map(), true).theme?.desk_color).toBe(dark.desk_color)
  })
})

describe('2D <-> 3D shared state', () => {
  it('add/move/resize/delete in the layout document reflect in the 3D scene', () => {
    const base = makeLayout({ office_size: { width: 32, depth: 20 }, decor: [] })
    // Add (as either view's placement does)
    const added = {
      ...base,
      decor: [{ id: 'sofa1', kind: 'sofa' as const, x: 10, y: 10, w: 5, h: 2 }],
      desks: [...base.desks, { id: 'desk9', label: 'N', x: 20, y: 12, w: 3, h: 2, employee_id: 'emp9' }],
    }
    let state = buildSceneState(added, new Map())
    expect(state.decor?.map((d) => d.id)).toEqual(['sofa1'])
    expect(state.desks.map((d) => d.id)).toContain('desk9')
    expect(state.avatars.find((a) => a.employeeId === 'emp9')?.deskId).toBe('desk9')

    // Move + resize
    const moved = {
      ...added,
      decor: [{ ...added.decor[0], x: 14, y: 6, w: 6, h: 3 }],
      desks: added.desks.map((d) => (d.id === 'desk9' ? { ...d, x: 4, y: 15 } : d)),
    }
    state = buildSceneState(moved, new Map())
    const sofa = state.decor![0]
    expect(sofa.centerX).toBeCloseTo((14 + 3) * WORLD_SCALE)
    expect(sofa.centerZ).toBeCloseTo((6 + 1.5) * WORLD_SCALE)
    expect(sofa.width).toBeCloseTo(6 * WORLD_SCALE)
    const avatar = state.avatars.find((a) => a.employeeId === 'emp9')!
    expect(avatar.x).toBeCloseTo((4 + 1.5) * WORLD_SCALE)
    expect(avatar.z).toBeCloseTo((15 + 2 + 0.8) * WORLD_SCALE)

    // Delete
    const deleted = { ...moved, decor: [], desks: moved.desks.filter((d) => d.id !== 'desk9') }
    state = buildSceneState(deleted, new Map())
    expect(state.decor).toEqual([])
    expect(state.desks.map((d) => d.id)).not.toContain('desk9')
    expect(state.avatars.map((a) => a.employeeId)).not.toContain('emp9')
  })

  it('world<->cell mapping is the exact inverse used by 3D dragging', () => {
    const rect = { x: 7, y: 11, w: 5, h: 2 }
    const world = gridRectToWorld(rect)
    const cell = worldPointToCellFloat({ x: world.centerX, z: world.centerZ })
    expect(cell.x).toBeCloseTo(rect.x + rect.w / 2)
    expect(cell.y).toBeCloseTo(rect.y + rect.h / 2)
    expect(itemRectOf(makeLayout({ decor: [{ id: 'd1', kind: 'rug', ...rect }] }), 'decor', 'd1'))
      .toEqual(rect)
    expect(itemRectOf(makeLayout(), 'decor', 'missing')).toBeNull()
  })

  it('floor is exactly office_size even with no main room or extra origin rooms', () => {
    const noMain = buildSceneState(makeLayout({
      office_size: { width: 44, depth: 28 },
      rooms: [{ id: 'side', name: 'Side', x: 30, y: 20, w: 8, h: 6 }],
    }), new Map())
    expect(noMain.rooms[0]).toMatchObject({ id: 'room_main' })
    expect(noMain.rooms[0].width).toBeCloseTo(44 * WORLD_SCALE)
    expect(noMain.rooms[0].depth).toBeCloseTo(28 * WORLD_SCALE)
    expect(noMain.rooms[1].width).toBeCloseTo(8 * WORLD_SCALE)

    // A user room placed at the origin is NOT stretched to the floor
    // when a main room exists (it renders at its own rect, as in 2D).
    const withMain = buildSceneState(makeLayout({
      office_size: { width: 32, depth: 20 },
      rooms: [
        { id: 'room_main', name: 'Main', x: 0, y: 0, w: 32, h: 20 },
        { id: 'added', name: 'Added', x: 0, y: 0, w: 8, h: 6 },
      ],
    }), new Map())
    expect(withMain.rooms[0].width).toBeCloseTo(32 * WORLD_SCALE)
    expect(withMain.rooms[1]).toMatchObject({ id: 'added' })
    expect(withMain.rooms[1].width).toBeCloseTo(8 * WORLD_SCALE)
    expect(withMain.rooms[1].depth).toBeCloseTo(6 * WORLD_SCALE)
  })

  it('camera frame follows office resize (target, distance, maxDistance)', () => {
    const small = cameraFrameForBounds(layoutBounds(makeLayout({ office_size: { width: 24, depth: 16 } })), 1.6, 'iso')
    const large = cameraFrameForBounds(layoutBounds(makeLayout({ office_size: { width: 56, depth: 36 } })), 1.6, 'iso')
    expect(large.target.x).toBeCloseTo(28 * WORLD_SCALE)
    expect(large.target.z).toBeCloseTo(18 * WORLD_SCALE)
    expect(large.position.x).toBeGreaterThan(small.position.x)
    expect(large.position.y).toBeGreaterThan(small.position.y)
    expect(large.maxDistance).toBeGreaterThan(small.maxDistance)
    const top = cameraFrameForBounds(layoutBounds(makeLayout({ office_size: { width: 56, depth: 36 } })), 1.6, 'top')
    expect(top.position.x).toBeCloseTo(top.target.x)
    expect(top.position.y).toBeGreaterThan(large.position.y)
  })
})

describe('layout persistence round-trip (reload)', () => {
  it('parse normalizes the legacy main room and is idempotent after save', async () => {
    const { parseLayout, serializeLayout, syncMainRoom } = await import('../../api/office')
    const legacy = JSON.stringify({
      schema_version: 1,
      office_size: { width: 44, depth: 28 },
      rooms: [
        { id: 'room1', name: 'Office', x: 0, y: 0, w: 10, h: 8 },
        { id: 'added', name: 'Added', x: 0, y: 0, w: 8, h: 6 },
      ],
      desks: [{ id: 'desk1', label: 'A', x: 3, y: 4, w: 3, h: 2, room_id: 'room1', employee_id: 'emp1' }],
      zones: [],
      decor: [{ id: 'sofa1', kind: 'sofa', x: 12, y: 9, w: 5, h: 2 }],
      walls: [{ id: 'wall1', x: 20, y: 0, w: 1, h: 6 }],
      doors: [],
    })
    const parsed = parseLayout(legacy)
    expect(parsed.rooms[0]).toMatchObject({ id: 'room_main', x: 0, y: 0, w: 44, h: 28 })
    expect(parsed.rooms[1]).toMatchObject({ id: 'added', w: 8, h: 6 })
    expect(parsed.desks[0].room_id).toBe('room_main')
    expect(parsed.decor).toHaveLength(1)
    // Save -> reload: identical document, same scene in both views.
    const reloaded = parseLayout(serializeLayout(parsed))
    expect(reloaded).toEqual(parsed)
    expect(buildSceneState(reloaded, new Map()).rooms[0].width).toBeCloseTo(44 * WORLD_SCALE)
    expect(syncMainRoom(parsed)).toBe(parsed)
  })
})
