import { describe, it, expect, beforeEach, vi } from 'vitest'
import * as THREE from 'three'
import { buildOfficeScene, updatePresenceColors, updateAvatarAnimations, type CharacterTemplate } from './scene'
import type { SceneState, SceneRoom, SceneZone, SceneDesk, SceneAvatar, QualityPreset } from '../layoutBridge'

const mockCanvas = document.createElement('canvas')
Object.defineProperty(mockCanvas, 'getContext', {
  value: vi.fn(() => ({
    fillStyle: '',
    strokeStyle: '',
    lineWidth: 1,
    globalAlpha: 1,
    font: '',
    direction: '',
    textAlign: '',
    textBaseline: '',
    fillText: vi.fn(),
    fillRect: vi.fn(),
    strokeRect: vi.fn(),
    ellipse: vi.fn(),
    closePath: vi.fn(),
    save: vi.fn(),
    restore: vi.fn(),
    beginPath: vi.fn(),
    roundRect: vi.fn(),
    fill: vi.fn(),
    stroke: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    bezierCurveTo: vi.fn(),
    arc: vi.fn(),
    createLinearGradient: vi.fn(() => ({ addColorStop: vi.fn() })),
    measureText: vi.fn(() => ({ width: 100 })),
  })),
  writable: true,
})

vi.stubGlobal('document', {
  createElement: vi.fn(() => mockCanvas),
})

function createSampleSceneState(): SceneState {
  const rooms: SceneRoom[] = [
    { id: 'room-1', name: 'Main Office', centerX: 12, centerZ: 8, width: 24, depth: 16, color: '#3b82f6' },
    { id: 'room-2', name: 'Meeting Room', centerX: 40, centerZ: 8, width: 16, depth: 12, color: '#22c55e' },
  ]

  const zones: SceneZone[] = [
    { id: 'zone-1', name: 'Collaboration', centerX: 20, centerZ: 15, width: 10, depth: 8, color: '#8b5cf6' },
  ]

  const desks: SceneDesk[] = [
    { id: 'desk-1', label: 'Desk 1', centerX: 8, centerZ: 8, width: 1.6, depth: 1.2, roomId: 'room-1', employeeId: 'emp-1', employeeName: 'Alice' },
    { id: 'desk-2', label: 'Desk 2', centerX: 12, centerZ: 8, width: 1.6, depth: 1.2, roomId: 'room-1', employeeId: 'emp-2', employeeName: 'Bob' },
    { id: 'desk-3', label: 'Desk 3', centerX: 16, centerZ: 8, width: 1.6, depth: 1.2, roomId: 'room-1', employeeId: null, employeeName: null },
    { id: 'desk-4', label: 'Desk 4', centerX: 40, centerZ: 8, width: 1.6, depth: 1.2, roomId: 'room-2', employeeId: 'emp-3', employeeName: 'Charlie' },
  ]

  const avatars: SceneAvatar[] = [
    { employeeId: 'emp-1', deskId: 'desk-1', name: 'Alice', title: 'Engineer', status: 'working', statusText: 'Coding', modelName: 'claude-3.5-sonnet', currentTaskTitle: 'Feature X', x: 8, z: 8.5, color: '#22c55e' },
    { employeeId: 'emp-2', deskId: 'desk-2', name: 'Bob', title: 'Designer', status: 'waiting_approval', statusText: 'Review needed', modelName: undefined, currentTaskTitle: 'Design Y', x: 12, z: 8.5, color: '#f59e0b' },
    { employeeId: 'emp-3', deskId: 'desk-4', name: 'Charlie', title: 'Manager', status: 'blocked', statusText: 'Blocked', modelName: 'gpt-4', currentTaskTitle: 'Planning', x: 40, z: 8.5, color: '#ef4444' },
  ]

  return { rooms, zones, desks, avatars }
}

describe('buildOfficeScene', () => {
  let result: ReturnType<typeof buildOfficeScene>

  beforeEach(() => {
    const state = createSampleSceneState()
    result = buildOfficeScene(state, 'medium')
  })

  it('creates a root group with correct name', () => {
    expect(result.group.name).toBe('office-scene')
    expect(result.group).toBeInstanceOf(THREE.Group)
  })

  it('has correct number of avatar meshes', () => {
    expect(result.avatarMeshes.size).toBe(3)
    expect(result.avatarMeshes.has('emp-1')).toBe(true)
    expect(result.avatarMeshes.has('emp-2')).toBe(true)
    expect(result.avatarMeshes.has('emp-3')).toBe(true)
  })

  it('has correct number of label sprites', () => {
    expect(result.labelSprites.size).toBe(3)
    expect(result.labelSprites.has('emp-1')).toBe(true)
    expect(result.labelSprites.has('emp-2')).toBe(true)
    expect(result.labelSprites.has('emp-3')).toBe(true)
  })

  it('sets userData.employeeId on avatar meshes', () => {
    for (const [id, mesh] of result.avatarMeshes) {
      expect(mesh.userData.employeeId).toBe(id)
      mesh.traverse((child) => {
        if (child instanceof THREE.Mesh || child instanceof THREE.Sprite) {
          expect(child.userData.employeeId).toBe(id)
        }
      })
    }
  })

  it('sets userData.employeeId on room meshes', () => {
    result.group.traverse((child) => {
      if (child instanceof THREE.Mesh && child.userData.employeeId?.startsWith('room-')) {
        expect(child.userData.employeeId).toMatch(/^room-\d+$/)
      }
    })
  })

  it('sets userData.employeeId on desk meshes', () => {
    result.group.traverse((child) => {
      if (child instanceof THREE.Mesh && child.userData.employeeId?.startsWith('desk-')) {
        expect(child.userData.employeeId).toMatch(/^desk-\d+$/)
      }
    })
  })

  it('sets userData.employeeId on zone meshes', () => {
    result.group.traverse((child) => {
      if (child instanceof THREE.Mesh && child.userData.employeeId?.startsWith('zone-')) {
        expect(child.userData.employeeId).toMatch(/^zone-\d+$/)
      }
    })
  })

  it('dispose does not throw', () => {
    expect(() => result.dispose()).not.toThrow()
  })

  it('triangle count is under 50000', () => {
    let totalTriangles = 0
    result.group.traverse((child) => {
      if (child instanceof THREE.Mesh && child.geometry?.index) {
        totalTriangles += child.geometry.index.count / 3
      } else if (child instanceof THREE.Mesh && child.geometry?.attributes?.position) {
        totalTriangles += child.geometry.attributes.position.count / 3
      }
    })
    expect(totalTriangles).toBeLessThan(50000)
  })

  it('builds rooms with floors and walls', () => {
    const rooms = Array.from(result.group.children).filter((c) => c.name.startsWith('room-'))
    expect(rooms.length).toBe(2)
    for (const room of rooms) {
      const meshes = Array.from(room.children).filter((c) => c instanceof THREE.Mesh)
      expect(meshes.length).toBeGreaterThanOrEqual(4)
    }
  })

  it('builds zones with translucent floors', () => {
    const zones = Array.from(result.group.children).filter((c) => c.name.startsWith('zone-'))
    expect(zones.length).toBe(1)
    const zoneMeshes = Array.from(zones[0].children).filter((c) => c instanceof THREE.Mesh)
    expect(zoneMeshes.length).toBeGreaterThan(1) // carpet + border + furniture
    const floorMat = zoneMeshes[0].material as THREE.MeshLambertMaterial
    expect(floorMat.transparent).toBe(true)
    expect(floorMat.opacity).toBeLessThan(1)
  })

  it('builds desks with top, legs, and monitor for assigned desks', () => {
    const desks = Array.from(result.group.children).filter((c) => c.name.startsWith('desk-'))
    expect(desks.length).toBe(4)
    for (const desk of desks) {
      const meshes = Array.from(desk.children).filter((c) => c instanceof THREE.Mesh)
      const hasTop = meshes.some((m) => m.position.y > 0.7 && m.position.y < 0.85)
      const hasLegs = meshes.some((m) => m.position.y > 0.1 && m.position.y < 0.5)
      const hasMonitor = meshes.some((m) => m.position.y > 0.9)
      expect(hasTop).toBe(true)
      expect(hasLegs).toBe(true)
      const deskId = desk.name.replace('desk-', '')
      // Every small desk carries screen+keyboard+mouse now.
      expect(hasMonitor).toBe(true)
    }
  })

  it('builds avatars with body, head, ring, and label', () => {
    for (const [id, avatar] of result.avatarMeshes) {
      const meshes: THREE.Mesh[] = []
      avatar.traverse((c) => { if (c instanceof THREE.Mesh) meshes.push(c) })
      const sprites = Array.from(avatar.children).filter((c) => c instanceof THREE.Sprite)
      expect(meshes.length).toBeGreaterThanOrEqual(3)
      expect(sprites.length).toBe(1)
      const body = meshes.find((m) => m.position.y < 1)
      const head = meshes.find((m) => m.position.y > 1)
      const ring = meshes.find((m) => m.rotation.x === -Math.PI / 2)
      expect(body).toBeDefined()
      expect(head).toBeDefined()
      expect(ring).toBeDefined()
    }
  })

  it('shadows enabled for medium quality', () => {
    let hasShadows = false
    result.group.traverse((child) => {
      if (child instanceof THREE.Mesh) {
        if (child.castShadow || child.receiveShadow) {
          hasShadows = true
        }
      }
    })
    expect(hasShadows).toBe(true)
  })
})

describe('buildOfficeScene with low quality', () => {
  it('shadows disabled for low quality', () => {
    const state = createSampleSceneState()
    const result = buildOfficeScene(state, 'low')
    let hasShadows = false
    result.group.traverse((child) => {
      if (child instanceof THREE.Mesh) {
        if (child.castShadow || child.receiveShadow) {
          hasShadows = true
        }
      }
    })
    expect(hasShadows).toBe(false)
    result.dispose()
  })
})

describe('updatePresenceColors', () => {
  let result: ReturnType<typeof buildOfficeScene>
  let state: SceneState

  beforeEach(() => {
    state = createSampleSceneState()
    result = buildOfficeScene(state, 'medium')
  })

  afterEach(() => {
    result.dispose()
  })

  it('updates avatar body and head colors', () => {
    const newState: SceneState = {
      ...state,
      avatars: state.avatars.map((a) => ({ ...a, color: '#ff0000', status: 'blocked', statusText: 'New blocked' })),
    }
    updatePresenceColors(result.group, newState)

    for (const [id, avatar] of result.avatarMeshes) {
      const newAvatar = newState.avatars.find((a) => a.employeeId === id)
      if (!newAvatar) continue
      avatar.traverse((child) => {
        if (child instanceof THREE.Mesh && child.material && child.material.name === 'presence') {
          expect(child.material.color.getHexString()).toBe(newAvatar.color.replace('#', ''))
        } else if (child instanceof THREE.Mesh && Array.isArray(child.material)) {
          for (const mat of child.material) {
            if (mat.name === 'presence') {
              expect(mat.color.getHexString()).toBe(newAvatar.color.replace('#', ''))
            }
          }
        }
      })
    }
  })

  it('updates presence ring colors', () => {
    const newState: SceneState = {
      ...state,
      avatars: state.avatars.map((a) => ({ ...a, color: '#00ff00', status: 'working', statusText: 'New working' })),
    }
    updatePresenceColors(result.group, newState)

    for (const [id, avatar] of result.avatarMeshes) {
      avatar.traverse((child) => {
        if (child instanceof THREE.Mesh && child.material && child.material.name === 'presence' && child.rotation.x === -Math.PI / 2) {
          expect(child.material.color.getHexString()).toBe('00ff00')
        }
      })
    }
  })

  it('updates label textures when status text changes', () => {
    const newState: SceneState = {
      ...state,
      avatars: state.avatars.map((a) => ({ ...a, statusText: 'Updated status' })),
    }
    updatePresenceColors(result.group, newState)

    for (const [id, avatar] of result.avatarMeshes) {
      avatar.traverse((child) => {
        if (child instanceof THREE.Sprite && child.material?.map) {
          expect(child.material.map).toBeInstanceOf(THREE.CanvasTexture)
        }
      })
    }
  })

  it('handles Arabic text in labels', () => {
    const arabicState: SceneState = {
      ...state,
      avatars: state.avatars.map((a) => ({ ...a, name: 'أحمد', statusText: 'يعمل' })),
    }
    const arabicResult = buildOfficeScene(arabicState, 'medium')
    expect(arabicResult.labelSprites.size).toBe(3)
    arabicResult.dispose()
  })
})

describe('edge cases', () => {
  it('handles empty scene state', () => {
    const emptyState: SceneState = { rooms: [], zones: [], desks: [], avatars: [] }
    const result = buildOfficeScene(emptyState, 'low')
    expect(result.avatarMeshes.size).toBe(0)
    expect(result.labelSprites.size).toBe(0)
    expect(() => result.dispose()).not.toThrow()
    result.dispose()
  })

  it('handles scene with only rooms and zones', () => {
    const state: SceneState = {
      rooms: [{ id: 'room-1', name: 'Room', centerX: 10, centerZ: 10, width: 20, depth: 20 }],
      zones: [{ id: 'zone-1', name: 'Zone', centerX: 10, centerZ: 10, width: 10, depth: 10 }],
      desks: [],
      avatars: [],
    }
    const result = buildOfficeScene(state, 'medium')
    expect(result.avatarMeshes.size).toBe(0)
    expect(result.group.children.length).toBe(2)
    result.dispose()
  })

  it('unassigned desks still carry screen and keyboard', () => {
    const state = createSampleSceneState()
    state.desks.push({ id: 'desk-5', label: 'Empty', centerX: 20, centerZ: 12, width: 1.6, depth: 1.2, roomId: 'room-1', employeeId: null })
    const result = buildOfficeScene(state, 'medium')
    const desk5 = result.group.children.find((c) => c.name === 'desk-desk-5')
    expect(desk5).toBeDefined()
    const meshes = Array.from(desk5!.children).filter((c) => c instanceof THREE.Mesh)
    const hasMonitor = meshes.some((m) => m.position.y > 0.9)
    expect(hasMonitor).toBe(true)
    result.dispose()
  })
})

describe('GLB character template', () => {
  function fakeTemplate(): CharacterTemplate {
    const root = new THREE.Group()
    const hips = new THREE.Bone()
    hips.name = 'hips'
    const shirt = new THREE.MeshStandardMaterial({ color: '#000000' })
    shirt.name = 'Shirt'
    const mesh = new THREE.SkinnedMesh(new THREE.SphereGeometry(0.3, 8, 6), shirt)
    mesh.add(hips)
    mesh.bind(new THREE.Skeleton([hips]))
    root.add(mesh)
    const track = new THREE.VectorKeyframeTrack('hips.position', [0, 1], [0, 0, 0, 0, 0.1, 0])
    return {
      scene: root,
      animations: [new THREE.AnimationClip('idle', 1, [track]), new THREE.AnimationClip('typing', 1, [track])],
    }
  }

  it('clones a skinned, tinted character per employee and animates it', () => {
    const state = createSampleSceneState()
    const template = fakeTemplate()
    const result = buildOfficeScene(state, 'low', template)
    expect(result.avatarMeshes.size).toBe(3)
    for (const avatar of result.avatarMeshes.values()) {
      let skinned = 0
      avatar.traverse((child) => {
        if ((child as THREE.SkinnedMesh).isSkinnedMesh) {
          skinned++
          const mat = (child as THREE.SkinnedMesh).material as THREE.MeshLambertMaterial
          expect(mat.name).toBe('Shirt')
          expect(mat.color.getHexString()).not.toBe('000000') // tinted per employee
        }
      })
      expect(skinned).toBe(1)
    }
    // Status-driven clip switching must not throw (wave clip absent here).
    expect(() => updateAvatarAnimations(0.016, state)).not.toThrow()
    const waiting: SceneState = {
      ...state,
      avatars: state.avatars.map((a) => ({ ...a, status: 'waiting_approval' as const })),
    }
    expect(() => updateAvatarAnimations(0.016, waiting)).not.toThrow()
    result.dispose()
    // Shared template geometry survives avatar disposal.
    let templateGeometryAlive = false
    template.scene.traverse((child) => {
      if ((child as THREE.SkinnedMesh).isSkinnedMesh) {
        templateGeometryAlive = !!(child as THREE.SkinnedMesh).geometry.attributes.position
      }
    })
    expect(templateGeometryAlive).toBe(true)
  })
})

describe('desk chairs (3D)', () => {
  it('every desk has exactly one chair, including the empty desk', () => {
    const state = createSampleSceneState()
    const result = buildOfficeScene(state, 'medium')
    const desks = result.group.children.filter((c) => c.name.startsWith('desk-'))
    expect(desks).toHaveLength(state.desks.length)
    for (const desk of desks) {
      const chairs = desk.children.filter((c) => c.name === 'desk-chair')
      expect(chairs).toHaveLength(1)
      // Seat, back, arms, lift and caster base: a real chair, not a slab.
      let meshes = 0
      chairs[0].traverse((child) => { if (child instanceof THREE.Mesh) meshes++ })
      expect(meshes).toBeGreaterThanOrEqual(12)
    }
    result.dispose()
  })
})

describe('office item identity tags (3D picking/dragging)', () => {
  it('tags room/zone/desk/decor/wall/door groups and avatar deskId', () => {
    const state = createSampleSceneState()
    state.decor = [{ id: 'sofa-1', kind: 'sofa', centerX: 4, centerZ: 4, width: 2.1, depth: 0.84 }]
    state.walls = [{ id: 'wall-1', centerX: 6, centerZ: 4, width: 0.42, depth: 2.52 }]
    state.doors = [{ id: 'door-1', centerX: 6, centerZ: 7, width: 0.42, depth: 0.84 }]
    const { group, avatarMeshes } = buildOfficeScene(state, 'medium')
    const tags = group.children
      .map((c) => c.userData.officeItem)
      .filter(Boolean)
    expect(tags).toContainEqual({ type: 'room', id: 'room-1' })
    expect(tags).toContainEqual({ type: 'zone', id: 'zone-1' })
    expect(tags).toContainEqual({ type: 'desk', id: 'desk-1' })
    expect(tags).toContainEqual({ type: 'decor', id: 'sofa-1' })
    expect(tags).toContainEqual({ type: 'wall', id: 'wall-1' })
    expect(tags).toContainEqual({ type: 'door', id: 'door-1' })
    expect(avatarMeshes.get('emp-1')?.userData.deskId).toBe('desk-1')
  })
})
