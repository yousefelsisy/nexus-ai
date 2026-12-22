import { describe, it, expect } from 'vitest'
import { detectRooms } from './rooms'
import type { OfficeLayoutData } from '../../api/office'

const base: OfficeLayoutData = {
  schema_version: 2,
  rooms: [{ id: 'r', name: 'Main', x: 0, y: 0, w: 22, h: 14 }],
  desks: [
    { id: 'd1', label: '1', x: 2, y: 2, w: 3, h: 2, employee_id: 'e1' },
    { id: 'd2', label: '2', x: 16, y: 2, w: 3, h: 2, employee_id: 'e2' },
  ],
  zones: [],
  walls: [
    { id: 'w1', x: 14, y: 0, w: 1, h: 5 }, { id: 'w2', x: 14, y: 7, w: 1, h: 7 },
    { id: 'w3', x: 21, y: 0, w: 1, h: 14 }, { id: 'w4', x: 14, y: 0, w: 8, h: 1 },
    { id: 'w5', x: 14, y: 13, w: 8, h: 1 },
  ],
  doors: [{ id: 'door', x: 14, y: 5, w: 1, h: 2 }],
  detected_rooms: [{ id: 'dept', name: 'قسم الهندسة', x: 15, y: 1, w: 6, h: 12, head_employee_id: 'e2' }],
}

describe('detectRooms', () => {
  it('detects wall-enclosed room with door, occupants and saved name/head', () => {
    const rooms = detectRooms(base)
    expect(rooms).toHaveLength(1)
    expect(rooms[0].name).toBe('قسم الهندسة')
    expect(rooms[0].headEmployeeId).toBe('e2')
    expect(rooms[0].desks.map(d => d.id)).toEqual(['d2'])
  })
  it('no walls means no detected rooms', () => {
    expect(detectRooms({ ...base, walls: [], doors: [] })).toEqual([])
  })
  it('open partition does not invent a room', () => {
    expect(detectRooms({ ...base, walls: [{ id: 'w', x: 14, y: 0, w: 1, h: 6 }] })).toEqual([])
  })
})
