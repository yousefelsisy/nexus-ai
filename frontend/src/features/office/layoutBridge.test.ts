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
      expect(pos.z).toBeCloseTo(6 * 0.42 + 0.32)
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
      expect(avatar.z).toBeCloseTo(3 * 0.42 + 0.32)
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
