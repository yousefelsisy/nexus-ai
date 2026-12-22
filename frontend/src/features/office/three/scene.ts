import * as THREE from 'three'
import type { SceneState, SceneRoom, SceneZone, SceneDesk, SceneAvatar, SceneWall, QualityPreset } from '../layoutBridge'
import { DEFAULT_THEME, type OfficeTheme } from '../../../api/office'

interface GeometryCacheKey {
  type: string
  params: string
}

interface MaterialCacheKey {
  type: string
  color: string
  transparent: boolean
  opacity: number
}

const geometryCache = new Map<string, THREE.BufferGeometry>()
const materialCache = new Map<string, THREE.Material>()

function getGeometry(key: GeometryCacheKey): THREE.BufferGeometry {
  const cacheKey = `${key.type}:${key.params}`
  let geom = geometryCache.get(cacheKey)
  if (!geom) {
    const dims = key.params.split(',').map((v) => parseFloat(v)).filter((v) => Number.isFinite(v))
    switch (key.type) {
      case 'box':
        geom = new THREE.BoxGeometry(dims[0] ?? 1, dims[1] ?? 1, dims[2] ?? 1)
        break
      case 'cylinder':
        geom = new THREE.CylinderGeometry(dims[0] ?? 0.3, dims[1] ?? dims[0] ?? 0.3, dims[2] ?? 1, 10)
        break
      case 'sphere':
        geom = new THREE.SphereGeometry(dims[0] ?? 0.5, 16, 12)
        break
      case 'ring':
        geom = new THREE.RingGeometry(0.36, 0.47, 28)
        break
      case 'plane':
        geom = new THREE.PlaneGeometry(dims[0] ?? 1, dims[1] ?? 1)
        break
    }
    if (geom) geometryCache.set(cacheKey, geom)
  }
  return geom! // shared: one GPU buffer per distinct shape, never mutated
}

function getMaterial(key: MaterialCacheKey): THREE.Material {
  const cacheKey = `${key.type}:${key.color}:${key.transparent}:${key.opacity}`
  let mat = materialCache.get(cacheKey)
  if (!mat) {
    const color = new THREE.Color(key.color.startsWith('#') || key.color.startsWith('rgb') ? key.color : `#${key.color}`)
    switch (key.type) {
      case 'lambert':
        mat = new THREE.MeshLambertMaterial({
          color,
          transparent: key.transparent,
          opacity: key.opacity,
        })
        break
      case 'basic':
        mat = new THREE.MeshBasicMaterial({
          color,
          transparent: key.transparent,
          opacity: key.opacity,
          depthTest: false,
        })
        break
    }
    if (mat) materialCache.set(cacheKey, mat)
  }
  return mat! // shared: one program/uniform set per distinct material
}

/** Shared material built once (textured/emissive variants getMaterial can't key). */
function sharedMaterial(key: string, create: () => THREE.Material): THREE.Material {
  let mat = materialCache.get(key)
  if (!mat) { mat = create(); materialCache.set(key, mat) }
  return mat
}

function createLabelTexture(
  name: string,
  statusText: string,
  isArabic: boolean
): THREE.CanvasTexture | null {
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  if (!ctx) return null

  const padding = 12
  const fontSize = 20
  const lineHeight = fontSize + 4
  ctx.font = `${fontSize}px system-ui, sans-serif`
  ctx.direction = isArabic ? 'rtl' : 'ltr'

  const nameWidth = ctx.measureText(name).width
  const statusWidth = ctx.measureText(statusText).width
  const textWidth = Math.max(nameWidth, statusWidth)
  const width = textWidth + padding * 2
  const height = lineHeight * (statusText ? 2 : 1) + padding * 2

  canvas.width = width
  canvas.height = height

  ctx.fillStyle = 'rgba(17, 24, 39, 0.9)'
  ctx.beginPath()
  const radius = 8
  ctx.roundRect(0, 0, width, height, radius)
  ctx.fill()

  ctx.fillStyle = '#ffffff'
  ctx.font = `${fontSize}px system-ui, sans-serif`
  ctx.direction = isArabic ? 'rtl' : 'ltr'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(name, width / 2, lineHeight / 2 + padding)
  if (statusText) ctx.fillText(statusText, width / 2, lineHeight * 1.5 + padding)

  const texture = new THREE.CanvasTexture(canvas)
  texture.needsUpdate = true
  return texture
}

function containsArabic(text: string): boolean {
  return /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/.test(text)
}

/**
 * Loaded GLB employee character (tools/blender/make_character.py ->
 * frontend/public/models/employee.glb). When present, avatars are skinned
 * clones animated with an AnimationMixer; when null (still loading or load
 * failed) the procedural cylinder/sphere avatar below is the fallback.
 */
export interface CharacterTemplate {
  scene: THREE.Object3D
  animations: THREE.AnimationClip[]
}

const SHIRT_PALETTE = ['#2563eb', '#ea580c', '#16a34a', '#9333ea', '#db2777', '#0891b2']
const SKIN_TONES = ['#ffdbac', '#f1c27d', '#e0ac69', '#c68642', '#8d5524']
const HAIR_COLORS = ['#2b2118', '#4a3220', '#111111', '#6b4a2b', '#8a8d91', '#7c3f21']
const PANTS_COLORS = ['#334155', '#1f2937', '#475569', '#3b2f4a']

function hashId(id: string): number {
  return [...id].reduce((a, c) => a + c.charCodeAt(0), 0)
}

/** Clone a skinned template, rebinding each SkinnedMesh to the cloned bones. */
function cloneCharacter(template: CharacterTemplate): THREE.Object3D {
  const clone = template.scene.clone(true)
  const cloneBones = new Map<string, THREE.Bone>()
  clone.traverse((o) => {
    if ((o as THREE.Bone).isBone) cloneBones.set(o.name, o as THREE.Bone)
  })
  clone.traverse((o) => {
    const sm = o as THREE.SkinnedMesh
    if (sm.isSkinnedMesh) {
      const bones = sm.skeleton.bones.map((b) => cloneBones.get(b.name) ?? b)
      sm.skeleton = new THREE.Skeleton(bones, sm.skeleton.boneInverses)
      sm.bind(sm.skeleton, sm.bindMatrix)
      // Geometry is shared with the template/other clones: never dispose it
      // when this avatar's group is torn down.
      sm.userData.sharedGeometry = true
    }
  })
  return clone
}

/** Per-employee colors: cloned materials tinted by employee-id hash. */
function tintCharacter(root: THREE.Object3D, employeeId: string): void {
  const h = hashId(employeeId)
  const tints: Record<string, string> = {
    Shirt: SHIRT_PALETTE[h % SHIRT_PALETTE.length],
    Skin: SKIN_TONES[Math.floor(h / 7) % SKIN_TONES.length],
    Hair: HAIR_COLORS[Math.floor(h / 13) % HAIR_COLORS.length],
    Pants: PANTS_COLORS[Math.floor(h / 29) % PANTS_COLORS.length],
  }
  root.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return
    const mats = Array.isArray(o.material) ? o.material : [o.material]
    const next = mats.map((m) => {
      // Lambert (like the rest of the office) instead of the GLB's PBR
      // standard material: much cheaper on modest integrated GPUs. Shared
      // across employees who drew the same palette colour (never mutated).
      const base = 'color' in m ? (m as THREE.MeshStandardMaterial).color : new THREE.Color('#ffffff')
      const color = tints[m.name] ?? `#${base.getHexString()}`
      return sharedMaterial(`tint:${m.name}:${color}`, () => {
        const c = new THREE.MeshLambertMaterial({ color })
        c.name = m.name
        return c
      })
    })
    o.material = Array.isArray(o.material) ? next : next[0]
  })
}

function clipForStatus(status: string): string {
  if (status === 'working') return 'typing'
  if (status === 'waiting_approval') return 'wave'
  return 'idle'
}


// ---- Procedural canvas textures (shared, cheap on integrated GPUs) ----
const textureCache = new Map<string, THREE.CanvasTexture>()
function canvasTexture(key: string, w: number, h: number, draw: (c: CanvasRenderingContext2D) => void): THREE.CanvasTexture {
  let t = textureCache.get(key)
  if (!t) {
    const cv = document.createElement('canvas'); cv.width = w; cv.height = h
    const ctx = cv.getContext('2d')!
    draw(ctx)
    t = new THREE.CanvasTexture(cv)
    t.colorSpace = THREE.SRGBColorSpace
    t.anisotropy = 4
    textureCache.set(key, t)
  }
  return t
}
function floorTexture(): THREE.CanvasTexture {
  const t = canvasTexture('floor-planks', 256, 256, (c) => {
    c.fillStyle = '#e8e2d8'; c.fillRect(0, 0, 256, 256)
    for (let row = 0; row < 4; row++) {
      const y = row * 64
      c.fillStyle = row % 2 ? '#ddd4c6' : '#efe8dc'; c.fillRect(0, y, 256, 64)
      c.strokeStyle = 'rgba(90,70,50,.45)'; c.lineWidth = 2
      c.beginPath(); c.moveTo(0, y); c.lineTo(256, y); c.stroke()
      const joint = (row * 97) % 256
      c.beginPath(); c.moveTo(joint, y); c.lineTo(joint, y + 64); c.stroke()
      c.strokeStyle = 'rgba(120,95,65,.18)'; c.lineWidth = 1
      for (let i = 0; i < 5; i++) {
        c.beginPath(); c.moveTo(0, y + 10 + i * 12)
        c.bezierCurveTo(80, y + 6 + i * 12, 170, y + 16 + i * 12, 256, y + 10 + i * 12); c.stroke()
      }
    }
  })
  t.wrapS = t.wrapT = THREE.RepeatWrapping
  return t
}
function screenTexture(occupied: boolean): THREE.CanvasTexture {
  return canvasTexture(occupied ? 'screen-on' : 'screen-off', 256, 160, (c) => {
    const g = c.createLinearGradient(0, 0, 256, 160)
    g.addColorStop(0, occupied ? '#0e2a47' : '#1e293b'); g.addColorStop(1, occupied ? '#123a5e' : '#0f172a')
    c.fillStyle = g; c.fillRect(0, 0, 256, 160)
    c.fillStyle = 'rgba(255,255,255,.14)'; c.fillRect(0, 0, 256, 18)
    ;['#f87171', '#fbbf24', '#34d399'].forEach((col, i) => { c.fillStyle = col; c.beginPath(); c.arc(12 + i * 16, 9, 4, 0, 7); c.fill() })
    if (!occupied) return
    const cols = ['#22d3ee', '#f59e0b', '#a5b4fc', '#34d399', '#f472b6']
    for (let i = 0; i < 9; i++) {
      c.fillStyle = cols[i % cols.length]; c.globalAlpha = 0.85
      c.fillRect(14 + (i % 3) * 18, 30 + i * 13, 60 + ((i * 37) % 110), 6)
    }
    c.globalAlpha = 1
  })
}
function posterTexture(kind: number): THREE.CanvasTexture {
  return canvasTexture(`poster-${kind}`, 128, 160, (c) => {
    const palettes = [['#0ea5e9', '#f59e0b'], ['#8b5cf6', '#22d3ee'], ['#f97316', '#fde68a']]
    const [a, b] = palettes[kind % 3]
    c.fillStyle = '#f8fafc'; c.fillRect(0, 0, 128, 160)
    c.fillStyle = a; c.beginPath(); c.arc(64, 62, 34, 0, 7); c.fill()
    c.fillStyle = b; c.beginPath(); c.arc(84, 46, 18, 0, 7); c.fill()
    c.fillStyle = '#1e293b'; c.fillRect(24, 116, 80, 8); c.fillRect(38, 132, 52, 6)
  })
}
function nightWindowTexture(): THREE.CanvasTexture {
  return canvasTexture('night-window', 256, 160, (c) => {
    const g = c.createLinearGradient(0, 0, 0, 160)
    g.addColorStop(0, '#0b1e3f'); g.addColorStop(1, '#1d3a63')
    c.fillStyle = g; c.fillRect(0, 0, 256, 160)
    c.fillStyle = '#fef9c3'; c.beginPath(); c.arc(205, 38, 17, 0, 7); c.fill()
    c.fillStyle = '#0b1e3f'; c.beginPath(); c.arc(196, 32, 15, 0, 7); c.fill()
    c.fillStyle = '#ffffff'
    for (let i = 0; i < 60; i++) { c.globalAlpha = 0.35 + ((i * 13) % 60) / 100; c.fillRect((i * 47) % 256, (i * 29) % 130, 2, 2) }
    c.globalAlpha = 1; c.fillStyle = '#081426'
    c.fillRect(0, 128, 256, 32)
    c.fillStyle = '#fbbf24'
    for (let i = 0; i < 14; i++) c.fillRect(8 + i * 18, 136 + (i % 3) * 7, 5, 5)
  })
}
function box(w: number, h: number, d: number, color: string, x: number, y: number, z: number): THREE.Mesh {
  const m = new THREE.Mesh(getGeometry({ type: 'box', params: `${w},${h},${d}` }),
    getMaterial({ type: 'lambert', color, transparent: false, opacity: 1 }))
  m.position.set(x, y, z); return m
}
function buildPlant(x: number, z: number, s = 1, quality: QualityPreset = 'low'): THREE.Group {
  const g = new THREE.Group()
  const pot = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '0.16,0.12,0.28' }),
    getMaterial({ type: 'lambert', color: '#b45309', transparent: false, opacity: 1 }))
  pot.position.set(x, 0.14 * s, z); pot.scale.setScalar(s); g.add(pot)
  const trunk = box(0.04, 0.4, 0.04, '#5b4632', x, 0.45 * s, z); trunk.scale.setScalar(s); g.add(trunk)
  const greens = ['#15803d', '#16a34a', '#22c55e', '#166534']
  for (let i = 0; i < 7; i++) {
    const leaf = new THREE.Mesh(getGeometry({ type: 'sphere', params: '0.17' }),
      getMaterial({ type: 'lambert', color: greens[i % 4], transparent: false, opacity: 1 }))
    const a = (i / 7) * Math.PI * 2
    leaf.position.set(x + Math.cos(a) * 0.16 * s, (0.78 + (i % 3) * 0.13) * s, z + Math.sin(a) * 0.16 * s)
    leaf.scale.set(1, 1.25, 1).multiplyScalar(s); leaf.castShadow = quality !== 'low'; g.add(leaf)
  }
  return g
}

function buildRoom(room: SceneRoom, quality: QualityPreset, theme: OfficeTheme): THREE.Group {
  const group = new THREE.Group()
  group.name = `room-${room.id}`

  const floorGeom = getGeometry({ type: 'box', params: `${room.width},0.05,${room.depth}` })
  const floorColor = theme.floor_color
  const floorTex = floorTexture().clone()
  floorTex.needsUpdate = true
  floorTex.repeat.set(Math.max(2, room.width / 1.6), Math.max(2, room.depth / 1.6))
  const floorMat = new THREE.MeshLambertMaterial({ color: floorColor, map: floorTex })
  const floor = new THREE.Mesh(floorGeom, floorMat)
  floor.position.set(room.centerX, 0.025, room.centerZ)
  floor.receiveShadow = quality !== 'low'
  floor.userData.employeeId = room.id
  group.add(floor)

  const wallHeight = 1.2
  const wallThickness = 0.15
  const wallColor = theme.wall_color
  const wallMat = getMaterial({ type: 'lambert', color: wallColor, transparent: false, opacity: 1 })

  const backWallGeom = getGeometry({ type: 'box', params: `${room.width},${wallHeight},${wallThickness}` })
  const backWall = new THREE.Mesh(backWallGeom, wallMat)
  backWall.position.set(room.centerX, wallHeight / 2, room.centerZ - room.depth / 2 + wallThickness / 2)
  backWall.castShadow = quality !== 'low'
  backWall.receiveShadow = quality !== 'low'
  backWall.userData.employeeId = room.id
  group.add(backWall)

  const leftWallGeom = getGeometry({ type: 'box', params: `${wallThickness},${wallHeight},${room.depth}` })
  const leftWall = new THREE.Mesh(leftWallGeom, wallMat)
  leftWall.position.set(room.centerX - room.width / 2 + wallThickness / 2, wallHeight / 2, room.centerZ)
  leftWall.castShadow = quality !== 'low'
  leftWall.receiveShadow = quality !== 'low'
  leftWall.userData.employeeId = room.id
  group.add(leftWall)

  const rightWallGeom = getGeometry({ type: 'box', params: `${wallThickness},${wallHeight},${room.depth}` })
  const rightWall = new THREE.Mesh(rightWallGeom, wallMat)
  rightWall.position.set(room.centerX + room.width / 2 - wallThickness / 2, wallHeight / 2, room.centerZ)
  rightWall.castShadow = quality !== 'low'
  rightWall.receiveShadow = quality !== 'low'
  rightWall.userData.employeeId = room.id
  group.add(rightWall)

  // ---- Decor: baseboards, night windows, posters, rug, plants, lamp ----
  const backZ = room.centerZ - room.depth / 2 + wallThickness
  group.add(box(room.width, 0.09, 0.03, '#f8fafc', room.centerX, 0.045, backZ + 0.02))
  const winCount = Math.max(1, Math.min(3, Math.floor(room.width / 3.2)))
  for (let i = 0; i < winCount; i++) {
    const wx = room.centerX + (i - (winCount - 1) / 2) * (room.width / Math.max(winCount, 1)) * 0.72
    const frame = box(1.9, 0.95, 0.05, '#f8fafc', wx, 0.78, backZ + 0.03); group.add(frame)
    const glass = new THREE.Mesh(getGeometry({ type: 'plane', params: '1.78,0.83' }),
      sharedMaterial('tex:night-window', () => new THREE.MeshBasicMaterial({ map: nightWindowTexture() })))
    glass.position.set(wx, 0.78, backZ + 0.06); group.add(glass)
    group.add(box(0.035, 0.83, 0.02, '#f8fafc', wx, 0.78, backZ + 0.07))
    group.add(box(1.78, 0.035, 0.02, '#f8fafc', wx, 0.78, backZ + 0.07))
  }
  for (let i = 0; i < 2; i++) {
    const px = room.centerX + (i === 0 ? -1 : 1) * (room.width / 2 - 0.55)
    const poster = new THREE.Mesh(getGeometry({ type: 'plane', params: '0.52,0.66' }),
      sharedMaterial(`tex:poster-${i}`, () => new THREE.MeshLambertMaterial({ map: posterTexture(i) })))
    poster.position.set(px, 0.8, backZ + 0.04); group.add(poster)
    group.add(box(0.58, 0.72, 0.02, '#334155', px, 0.8, backZ + 0.02))
  }
  const rug = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '1,1,0.015' }),
    getMaterial({ type: 'lambert', color: '#2a7f8f', transparent: false, opacity: 1 }))
  rug.scale.set(room.width * 0.26, 1, room.depth * 0.22)
  rug.position.set(room.centerX, 0.06, room.centerZ + room.depth * 0.08)
  rug.receiveShadow = quality !== 'low'; group.add(rug)
  const rugInner = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '1,1,0.016' }),
    getMaterial({ type: 'lambert', color: '#3595a5', transparent: false, opacity: 1 }))
  rugInner.scale.set(room.width * 0.225, 1, room.depth * 0.185)
  rugInner.position.copy(rug.position); group.add(rugInner)
  group.add(buildPlant(room.centerX - room.width / 2 + 0.45, room.centerZ + room.depth / 2 - 0.45, 1.15, quality))
  group.add(buildPlant(room.centerX + room.width / 2 - 0.45, backZ + 0.5, 0.95, quality))
  // Floor lamp with warm glowing shade (emissive look, no extra light cost)
  const lampX = room.centerX + room.width / 2 - 0.5, lampZ = room.centerZ + room.depth / 2 - 0.5
  group.add(box(0.05, 1.35, 0.05, '#334155', lampX, 0.675, lampZ))
  const shade = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '0.16,0.22,0.3' }),
    sharedMaterial('basic:lamp-shade', () => new THREE.MeshBasicMaterial({ color: '#fcd34d' })))
  shade.position.set(lampX, 1.45, lampZ); group.add(shade)

  return group
}

function buildZone(zone: SceneZone): THREE.Group {
  const group = new THREE.Group()
  group.name = `zone-${zone.id}`

  const floorGeom = getGeometry({ type: 'box', params: `${zone.width},0.03,${zone.depth}` })
  const zoneColor = zone.color ? new THREE.Color(zone.color).getHexString() : '#8b5cf6'
  const floorMat = getMaterial({ type: 'lambert', color: zoneColor, transparent: true, opacity: 0.25 })
  const floor = new THREE.Mesh(floorGeom, floorMat)
  floor.position.set(zone.centerX, 0.04, zone.centerZ)
  floor.userData.employeeId = zone.id
  group.add(floor)

  return group
}

function buildDesk(desk: SceneDesk, quality: QualityPreset, theme: OfficeTheme): THREE.Group {
  const group = new THREE.Group()
  group.name = `desk-${desk.id}`

  const topHeight = 0.08
  const topGeom = getGeometry({ type: 'box', params: `${desk.width},${topHeight},${desk.depth}` })
  const topMat = getMaterial({ type: 'lambert', color: theme.desk_color, transparent: false, opacity: 1 })
  const top = new THREE.Mesh(topGeom, topMat)
  top.position.set(desk.centerX, 0.72 + topHeight / 2, desk.centerZ)
  top.receiveShadow = quality !== 'low'
  top.userData.employeeId = desk.id
  group.add(top)

  const legHeight = 0.72
  const legSize = 0.06
  const legGeom = getGeometry({ type: 'box', params: `${legSize},${legHeight},${legSize}` })
  const legMat = getMaterial({ type: 'lambert', color: '#57534e', transparent: false, opacity: 1 })

  const halfW = desk.width / 2 - legSize / 2
  const halfD = desk.depth / 2 - legSize / 2
  const positions = [
    [halfW, halfD],
    [-halfW, halfD],
    [halfW, -halfD],
    [-halfW, -halfD],
  ]

  for (const [x, z] of positions) {
    const leg = new THREE.Mesh(legGeom, legMat)
    leg.position.set(desk.centerX + x, legHeight / 2, desk.centerZ + z)
    leg.castShadow = quality !== 'low'
    leg.receiveShadow = quality !== 'low'
    leg.userData.employeeId = desk.id
    group.add(leg)
  }

  // Every small desk carries its screen + keyboard + mouse, sized to the
  // desk top (1.26x0.84 m) so the seated character reads at real scale.
  const monitorMat = getMaterial({ type: 'lambert', color: '#1f2937', transparent: false, opacity: 1 })
  const screenMat = sharedMaterial(`tex:screen-${desk.employeeId ? 'on' : 'off'}`,
    () => new THREE.MeshBasicMaterial({ map: screenTexture(!!desk.employeeId) }))
  const monitor = new THREE.Mesh(getGeometry({ type: 'box', params: '0.62,0.38,0.035' }), monitorMat)
  monitor.position.set(desk.centerX - 0.08, 1.06, desk.centerZ - desk.depth / 2 + 0.14)
  monitor.castShadow = quality !== 'low'
  monitor.userData.employeeId = desk.id
  group.add(monitor)
  const screen = new THREE.Mesh(getGeometry({ type: 'box', params: '0.56,0.32,0.01' }), screenMat)
  screen.position.set(desk.centerX - 0.08, 1.06, desk.centerZ - desk.depth / 2 + 0.165)
  screen.userData.employeeId = desk.id
  group.add(screen)
  const stand = new THREE.Mesh(getGeometry({ type: 'box', params: '0.06,0.2,0.05' }), monitorMat)
  stand.position.set(desk.centerX - 0.08, 0.86, desk.centerZ - desk.depth / 2 + 0.14)
  stand.userData.employeeId = desk.id
  group.add(stand)
  const keyboard = new THREE.Mesh(
    getGeometry({ type: 'box', params: '0.46,0.025,0.16' }),
    getMaterial({ type: 'lambert', color: '#e5e7eb', transparent: false, opacity: 1 }),
  )
  keyboard.position.set(desk.centerX - 0.08, 0.775, desk.centerZ + desk.depth / 2 - 0.2)
  keyboard.userData.employeeId = desk.id
  group.add(keyboard)
  const mouse = new THREE.Mesh(
    getGeometry({ type: 'sphere', params: '0.045' }),
    getMaterial({ type: 'lambert', color: '#111827', transparent: false, opacity: 1 }),
  )
  mouse.scale.set(0.8, 0.55, 1.25)
  mouse.position.set(desk.centerX + 0.28, 0.785, desk.centerZ + desk.depth / 2 - 0.2)
  mouse.userData.employeeId = desk.id
  group.add(mouse)
  const keys = box(0.42, 0.008, 0.12, '#334155', desk.centerX - 0.08, 0.792, desk.centerZ + desk.depth / 2 - 0.2)
  group.add(keys)
  group.add(box(0.2, 0.012, 0.28, '#f8fafc', desk.centerX - desk.width / 2 + 0.2, 0.77, desk.centerZ + 0.05))
  group.add(box(desk.width, 0.02, 0.03, '#7c4a21', desk.centerX, 0.71, desk.centerZ + desk.depth / 2 - 0.015))
  const mug = new THREE.Mesh(
    getGeometry({ type: 'cylinder', params: '0.04,0.035,0.09' }),
    getMaterial({ type: 'lambert', color: '#0ea5e9', transparent: false, opacity: 1 }),
  )
  mug.position.set(desk.centerX + desk.width / 2 - 0.14, 0.81, desk.centerZ - desk.depth / 2 + 0.16)
  mug.userData.employeeId = desk.id
  group.add(mug)

  return group
}

function buildWall(wall: SceneWall, quality: QualityPreset, theme: OfficeTheme): THREE.Group {
  const group = new THREE.Group()
  group.name = `wall-${wall.id}`
  const h = 1.15
  const mesh = new THREE.Mesh(
    getGeometry({ type: 'box', params: `${Math.min(wall.width, wall.width > wall.depth ? wall.width : 0.16)},${h},${Math.min(wall.depth, wall.depth >= wall.width ? wall.depth : 0.16)}` }),
    getMaterial({ type: 'lambert', color: theme.wall_color, transparent: false, opacity: 1 }),
  )
  mesh.position.set(wall.centerX, h / 2, wall.centerZ)
  mesh.castShadow = quality !== 'low'
  mesh.receiveShadow = quality !== 'low'
  group.add(mesh)
  const cap = new THREE.Mesh(
    getGeometry({ type: 'box', params: `${Math.min(wall.width, wall.width > wall.depth ? wall.width : 0.16) + 0.04},0.05,${Math.min(wall.depth, wall.depth >= wall.width ? wall.depth : 0.16) + 0.04}` }),
    getMaterial({ type: 'lambert', color: '#f8fafc', transparent: false, opacity: 1 }),
  )
  cap.position.set(wall.centerX, h + 0.025, wall.centerZ)
  group.add(cap)
  return group
}

function buildDoor(door: SceneWall, theme: OfficeTheme): THREE.Group {
  // Open doorway: two posts + lintel, no panel blocking the opening.
  const group = new THREE.Group()
  group.name = `door-${door.id}`
  const horizontal = door.width >= door.depth
  const span = horizontal ? door.width : door.depth
  const mat = getMaterial({ type: 'lambert', color: theme.desk_color, transparent: false, opacity: 1 })
  for (const side of [-1, 1]) {
    const post = new THREE.Mesh(getGeometry({ type: 'box', params: '0.07,1.15,0.07' }), mat)
    post.position.set(
      door.centerX + (horizontal ? side * (span / 2 - 0.035) : 0), 0.575,
      door.centerZ + (horizontal ? 0 : side * (span / 2 - 0.035)),
    )
    group.add(post)
  }
  const lintel = new THREE.Mesh(
    getGeometry({ type: 'box', params: horizontal ? `${span},0.09,0.09` : `0.09,0.09,${span}` }), mat)
  lintel.position.set(door.centerX, 1.12, door.centerZ)
  group.add(lintel)
  return group
}

interface AvatarAnimationData {
  group: THREE.Group
  chair: THREE.Group
  // Procedural-fallback parts (null when the GLB character is used)
  torso: THREE.Mesh | null
  head: THREE.Mesh | null
  upperArmL: THREE.Mesh | null
  lowerArmL: THREE.Mesh | null
  upperArmR: THREE.Mesh | null
  lowerArmR: THREE.Mesh | null
  // GLB character animation (null on the procedural fallback)
  mixer: THREE.AnimationMixer | null
  actions: Map<string, THREE.AnimationAction>
  currentClip: string
  ring: THREE.Mesh
  status: string
  time: number
  baseX: number
  baseZ: number
  labelY: number
  labelSprite: THREE.Sprite | null
}

const avatarAnimations = new Map<string, AvatarAnimationData>()

/** Presence ring + readable nameplate sprite, shared by both avatar kinds. */
function addRingAndLabel(
  group: THREE.Group,
  avatar: SceneAvatar,
  ringZ: number,
  labelY: number,
): { ring: THREE.Mesh; labelSprite: THREE.Sprite | null } {
  const ringGeom = getGeometry({ type: 'ring', params: '' })
  // Cloned, not shared: presence updates recolour it and the animation
  // pulses its opacity per avatar.
  const ringMat = getMaterial({ type: 'basic', color: avatar.color, transparent: true, opacity: 0.4 }).clone()
  ringMat.name = 'presence'
  const ring = new THREE.Mesh(ringGeom, ringMat)
  ring.rotation.x = -Math.PI / 2
  ring.position.set(avatar.x, 0.02, ringZ)
  ring.userData.employeeId = avatar.employeeId
  group.add(ring)

  const isArabic = containsArabic(avatar.name) || containsArabic(avatar.statusText)
  const labelTexture = createLabelTexture(avatar.name, avatar.statusText, isArabic)
  let labelSprite: THREE.Sprite | null = null
  if (labelTexture) {
    const spriteMat = new THREE.SpriteMaterial({
      map: labelTexture,
      transparent: true,
      depthTest: false,
    })
    const sprite = new THREE.Sprite(spriteMat)
    sprite.position.set(avatar.x, labelY, ringZ)
    const aspect = labelTexture.image.width / labelTexture.image.height
    const spriteWidth = 0.42
    sprite.scale.set(spriteWidth, spriteWidth / aspect, 1)
    sprite.renderOrder = 10
    sprite.userData.employeeId = avatar.employeeId
    sprite.userData.labelTexture = labelTexture
    sprite.userData.labelKey = `${avatar.name}\n${avatar.statusText}`
    group.add(sprite)
    labelSprite = sprite
  }
  return { ring, labelSprite }
}

function buildAvatar(avatar: SceneAvatar, quality: QualityPreset, template?: CharacterTemplate | null): THREE.Group {
  const group = new THREE.Group()
  group.name = `avatar-${avatar.employeeId}`
  group.userData.employeeId = avatar.employeeId

  // Position: avatar.x, avatar.z is at desk position (from deskAvatarPosition)
  // Character sits at desk height ~0.72 + seat height
  const seatHeight = 0.45
  const deskSurfaceY = 0.72 + 0.04 // desk top + small gap
  const hipY = deskSurfaceY - 0.05 // slightly below desk surface

  // ---- CHAIR ----
  const seatZ = avatar.z
  const chairGroup = new THREE.Group()
  chairGroup.name = 'chair'

  // Seat
  const seatGeom = getGeometry({ type: 'box', params: '0.5,0.06,0.5' })
  const seatMat = getMaterial({ type: 'lambert', color: '#1e3a5f', transparent: false, opacity: 1 })
  const seat = new THREE.Mesh(seatGeom, seatMat)
  seat.position.set(avatar.x, seatHeight + 0.03, seatZ)
  seat.castShadow = quality !== 'low'
  seat.receiveShadow = quality !== 'low'
  seat.userData.employeeId = avatar.employeeId
  chairGroup.add(seat)

  // Seat legs
  const legGeom = getGeometry({ type: 'box', params: '0.04,0.45,0.04' })
  const legMat = getMaterial({ type: 'lambert', color: '#2a2a2a', transparent: false, opacity: 1 })
  const legPositions = [
    [-0.22, 0.22],
    [0.22, 0.22],
    [-0.22, -0.22],
    [0.22, -0.22],
  ]
  for (const [lx, lz] of legPositions) {
    const leg = new THREE.Mesh(legGeom, legMat)
    leg.position.set(avatar.x + lx, seatHeight / 2, seatZ + lz)
    leg.castShadow = quality !== 'low'
    leg.receiveShadow = quality !== 'low'
    leg.userData.employeeId = avatar.employeeId
    chairGroup.add(leg)
  }

  // Chair back
  const backGeom = getGeometry({ type: 'box', params: '0.5,0.55,0.04' })
  const back = new THREE.Mesh(backGeom, seatMat)
  back.position.set(avatar.x, seatHeight + 0.3, seatZ + 0.27)
  back.castShadow = quality !== 'low'
  back.receiveShadow = quality !== 'low'
  back.userData.employeeId = avatar.employeeId
  chairGroup.add(back)

  for (const side of [-1, 1]) {
    const arm = box(0.05, 0.04, 0.34, '#0f172a', avatar.x + side * 0.29, seatHeight + 0.22, seatZ + 0.02)
    arm.userData.employeeId = avatar.employeeId
    chairGroup.add(arm)
    const armPost = box(0.04, 0.2, 0.04, '#0f172a', avatar.x + side * 0.29, seatHeight + 0.1, seatZ + 0.14)
    armPost.userData.employeeId = avatar.employeeId
    chairGroup.add(armPost)
  }
  const pole = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '0.035,0.035,0.42' }),
    getMaterial({ type: 'lambert', color: '#64748b', transparent: false, opacity: 1 }))
  pole.position.set(avatar.x, 0.23, seatZ); pole.userData.employeeId = avatar.employeeId; chairGroup.add(pole)
  const base = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '0.3,0.32,0.04' }),
    getMaterial({ type: 'lambert', color: '#334155', transparent: false, opacity: 1 }))
  base.position.set(avatar.x, 0.03, seatZ); base.userData.employeeId = avatar.employeeId; chairGroup.add(base)
  group.add(chairGroup)

  if (template) {
    // ---- GLB CHARACTER (seated at the desk, facing the monitor at -Z) ----
    const character = cloneCharacter(template)
    character.position.set(avatar.x, 0, seatZ)
    character.scale.setScalar(1.06)
    character.rotation.y = Math.PI // glTF faces +Z; desk/monitor are at -Z
    tintCharacter(character, avatar.employeeId)
    character.traverse((o) => {
      o.userData.employeeId = avatar.employeeId
      if (o instanceof THREE.Mesh) {
        o.castShadow = quality !== 'low'
        o.receiveShadow = quality !== 'low'
        o.frustumCulled = false // skinned bounds do not follow the pose
      }
    })
    group.add(character)

    const labelY = 1.72 // above the seated head (~1.45 m)
    const { ring, labelSprite } = addRingAndLabel(group, avatar, seatZ, labelY)

    const mixer = new THREE.AnimationMixer(character)
    const actions = new Map<string, THREE.AnimationAction>()
    for (const clip of template.animations) {
      const action = mixer.clipAction(clip)
      action.setLoop(THREE.LoopRepeat, Infinity)
      actions.set(clip.name, action)
    }
    const currentClip = clipForStatus(avatar.status)
    const start = actions.get(currentClip) ?? actions.get('idle')
    if (start) {
      // Desynchronise employees so they do not type in unison.
      start.time = (hashId(avatar.employeeId) % 100) / 100 * start.getClip().duration
      start.play()
    }
    avatarAnimations.set(avatar.employeeId, {
      group, chair: chairGroup,
      torso: null, head: null, upperArmL: null, lowerArmL: null,
      upperArmR: null, lowerArmR: null,
      mixer, actions, currentClip,
      ring, status: avatar.status, time: 0,
      baseX: avatar.x, baseZ: avatar.z, labelY, labelSprite,
    })
    return group
  }

  // ---- TORSO (seated) ----
  const torsoHeight = 0.95
  const torsoRadius = 0.3
  const torsoGeom = getGeometry({ type: 'cylinder', params: `${torsoRadius},${torsoRadius * 0.9},${torsoHeight}` })
  const palette=['#2563eb','#ea580c','#16a34a','#9333ea','#db2777','#0891b2']; const shirt=palette[[...avatar.employeeId].reduce((a,c)=>a+c.charCodeAt(0),0)%palette.length]; const torsoMat = getMaterial({ type: 'lambert', color: shirt, transparent: false, opacity: 1 })
  torsoMat.name = 'shirt'
  const torso = new THREE.Mesh(torsoGeom, torsoMat)
  torso.position.set(avatar.x, hipY + torsoHeight / 2, avatar.z - 0.05)
  torso.castShadow = quality !== 'low'
  torso.receiveShadow = quality !== 'low'
  torso.userData.employeeId = avatar.employeeId
  group.add(torso)

  // ---- HEAD ----
  const headRadius = 0.26
  const headGeom = getGeometry({ type: 'sphere', params: `${headRadius}` })
  const headMat = getMaterial({ type: 'lambert', color: '#e8c5a0', transparent: false, opacity: 1 })
  headMat.name = 'skin'
  const head = new THREE.Mesh(headGeom, headMat)
  head.position.set(avatar.x, hipY + torsoHeight + headRadius * 0.9, avatar.z - 0.05)
  head.castShadow = quality !== 'low'
  head.receiveShadow = quality !== 'low'
  head.userData.employeeId = avatar.employeeId
  group.add(head)

  // ---- ARMS ----
  const shoulderY = hipY + torsoHeight * 0.85
  const shoulderOffsetX = torsoRadius + 0.02
  const upperArmLength = 0.3
  const lowerArmLength = 0.25
  const armRadius = 0.065

  const armGeom = getGeometry({ type: 'cylinder', params: `${armRadius},${armRadius * 0.8},${upperArmLength}` })
  const lowerArmGeom = getGeometry({ type: 'cylinder', params: `${armRadius * 0.8},${armRadius * 0.7},${lowerArmLength}` })
  const armMat = getMaterial({ type: 'lambert', color: shirt, transparent: false, opacity: 1 })
  armMat.name = 'shirt'

  // Left arm (upper)
  const upperArmL = new THREE.Mesh(armGeom, armMat)
  upperArmL.position.set(avatar.x - shoulderOffsetX, shoulderY - upperArmLength / 2, avatar.z - 0.05)
  upperArmL.castShadow = quality !== 'low'
  upperArmL.receiveShadow = quality !== 'low'
  upperArmL.userData.employeeId = avatar.employeeId
  upperArmL.userData.isUpperArm = true
  upperArmL.userData.side = 'left'
  group.add(upperArmL)

  // Left lower arm
  const lowerArmL = new THREE.Mesh(lowerArmGeom, armMat)
  lowerArmL.position.set(avatar.x - shoulderOffsetX, shoulderY - upperArmLength - lowerArmLength / 2, avatar.z - 0.05)
  lowerArmL.castShadow = quality !== 'low'
  lowerArmL.receiveShadow = quality !== 'low'
  lowerArmL.userData.employeeId = avatar.employeeId
  lowerArmL.userData.isLowerArm = true
  lowerArmL.userData.side = 'left'
  group.add(lowerArmL)

  // Right arm (upper)
  const upperArmR = new THREE.Mesh(armGeom, armMat)
  upperArmR.position.set(avatar.x + shoulderOffsetX, shoulderY - upperArmLength / 2, avatar.z - 0.05)
  upperArmR.castShadow = quality !== 'low'
  upperArmR.receiveShadow = quality !== 'low'
  upperArmR.userData.employeeId = avatar.employeeId
  upperArmR.userData.isUpperArm = true
  upperArmR.userData.side = 'right'
  group.add(upperArmR)

  // Right lower arm
  const lowerArmR = new THREE.Mesh(lowerArmGeom, armMat)
  lowerArmR.position.set(avatar.x + shoulderOffsetX, shoulderY - upperArmLength - lowerArmLength / 2, avatar.z - 0.05)
  lowerArmR.castShadow = quality !== 'low'
  lowerArmR.receiveShadow = quality !== 'low'
  lowerArmR.userData.employeeId = avatar.employeeId
  lowerArmR.userData.isLowerArm = true
  lowerArmR.userData.side = 'right'
  group.add(lowerArmR)

  // Hands (simple spheres at end of lower arms)
  const handGeom = getGeometry({ type: 'sphere', params: '0.07' })
  const handMat = getMaterial({ type: 'lambert', color: '#e8c5a0', transparent: false, opacity: 1 })

  const handL = new THREE.Mesh(handGeom, handMat)
  handL.position.set(avatar.x - shoulderOffsetX, shoulderY - upperArmLength - lowerArmLength, avatar.z - 0.05)
  handL.userData.employeeId = avatar.employeeId
  handL.userData.isHand = true
  handL.userData.side = 'left'
  group.add(handL)

  const handR = new THREE.Mesh(handGeom, handMat)
  handR.position.set(avatar.x + shoulderOffsetX, shoulderY - upperArmLength - lowerArmLength, avatar.z - 0.05)
  handR.userData.employeeId = avatar.employeeId
  handR.userData.isHand = true
  handR.userData.side = 'right'
  group.add(handR)

  const labelY = hipY + torsoHeight + headRadius * 2 + 0.35
  const { ring, labelSprite } = addRingAndLabel(group, avatar, avatar.z, labelY)

  // Store animation data for procedural animation in render loop
  const animData: AvatarAnimationData = {
    group,
    chair: chairGroup,
    torso,
    head,
    upperArmL,
    lowerArmL,
    upperArmR,
    lowerArmR,
    mixer: null,
    actions: new Map(),
    currentClip: '',
    ring,
    status: avatar.status,
    time: 0,
    baseX: avatar.x,
    baseZ: avatar.z,
    labelY,
    labelSprite,
  }
  avatarAnimations.set(avatar.employeeId, animData)

  return group
}

// Procedural animation update - call this in the render loop
export function updateAvatarAnimations(deltaTime: number, state: SceneState): void {
  const avatarMap = new Map(state.avatars.map((a) => [a.employeeId, a]))
  const prefersReduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

  avatarAnimations.forEach((anim, employeeId) => {
    const avatar = avatarMap.get(employeeId)
    if (!avatar) return

    anim.time += deltaTime
    anim.status = avatar.status

    const isWorking = avatar.status === 'working'
    const isWaiting = avatar.status === 'waiting_approval'
    const isBlocked = avatar.status === 'blocked'
    const isIdle = avatar.status === 'idle' || avatar.status === 'paused'

    // GLB character: typing when working, wave when waiting for approval,
    // seated idle otherwise. Crossfade on status change.
    if (anim.mixer) {
      const clip = clipForStatus(avatar.status)
      if (clip !== anim.currentClip) {
        const next = anim.actions.get(clip)
        const prev = anim.actions.get(anim.currentClip)
        if (next) {
          next.reset().play()
          if (prev && prev !== next) prev.crossFadeTo(next, 0.25, false)
          anim.currentClip = clip
        }
      }
      anim.mixer.timeScale = isBlocked || avatar.status === 'paused' ? 0.5 : 1
      if (!prefersReduced) anim.mixer.update(deltaTime)
      if (isWaiting) {
        const pulse = Math.sin(anim.time * 2.5) * 0.15 + 0.85
        anim.ring.scale.setScalar(0.8 + pulse * 0.4)
        ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.3 + pulse * 0.3
      } else if (isBlocked) {
        anim.ring.scale.setScalar(0.6)
        ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.2
      } else {
        anim.ring.scale.setScalar(1)
        ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.6
      }
      return
    }
    if (prefersReduced) return
    if (!anim.torso || !anim.head || !anim.upperArmL || !anim.lowerArmL || !anim.upperArmR || !anim.lowerArmR) return

    // Head bob (idle/working)
    if (isWorking || isIdle) {
      const bobAmount = isWorking ? 0.015 : 0.008
      const bobSpeed = isWorking ? 3 : 1.2
      anim.head.position.y = (anim.torso.position.y + 0.7 / 2 + 0.18 * 0.9) + Math.sin(anim.time * bobSpeed) * bobAmount
    } else {
      anim.head.position.y = anim.torso.position.y + 0.7 / 2 + 0.18 * 0.9
    }

    // Arm animations
    const shoulderY = anim.torso.position.y + 0.7 * 0.85
    const upperArmLength = 0.3
    const lowerArmLength = 0.25
    const shoulderOffsetX = 0.22 + 0.02

    if (isWorking) {
      // Typing animation - arms moving up/down alternately
      const typeSpeed = 4.5
      const typeAngle = Math.sin(anim.time * typeSpeed) * 0.5 // ~28 degrees
      const typeAngle2 = Math.sin(anim.time * typeSpeed + Math.PI) * 0.5 // opposite phase

      // Left arm
      anim.upperArmL.rotation.x = -0.3 + typeAngle
      anim.upperArmL.position.y = shoulderY - Math.cos(anim.upperArmL.rotation.x) * upperArmLength / 2
      anim.lowerArmL.rotation.x = -0.5 - typeAngle * 0.5
      anim.lowerArmL.position.y = shoulderY - upperArmLength - Math.cos(anim.lowerArmL.rotation.x) * lowerArmLength / 2

      // Right arm
      anim.upperArmR.rotation.x = -0.3 + typeAngle2
      anim.upperArmR.position.y = shoulderY - Math.cos(anim.upperArmR.rotation.x) * upperArmLength / 2
      anim.lowerArmR.rotation.x = -0.5 - typeAngle2 * 0.5
      anim.lowerArmR.position.y = shoulderY - upperArmLength - Math.cos(anim.lowerArmR.rotation.x) * lowerArmLength / 2
    } else if (isWaiting) {
      // Raised hand (right arm up) - waiting for approval
      const pulse = Math.sin(anim.time * 2.5) * 0.15 + 0.85
      anim.upperArmR.rotation.x = -1.8 // raised up
      anim.upperArmR.position.y = shoulderY - Math.cos(-1.8) * upperArmLength / 2
      anim.lowerArmR.rotation.x = 0.5
      anim.lowerArmR.position.y = shoulderY - upperArmLength - Math.cos(0.5) * lowerArmLength / 2

      // Left arm relaxed
      anim.upperArmL.rotation.x = -0.1
      anim.upperArmL.position.y = shoulderY - Math.cos(-0.1) * upperArmLength / 2
      anim.lowerArmL.rotation.x = -0.3
      anim.lowerArmL.position.y = shoulderY - upperArmLength - Math.cos(-0.3) * lowerArmLength / 2

      // Pulse ring
      anim.ring.scale.setScalar(0.8 + pulse * 0.4)
      ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.3 + pulse * 0.3
    } else if (isBlocked) {
      // Slumped posture - head down, arms hanging
      anim.head.position.y -= 0.05
      anim.head.rotation.x = 0.2
      anim.torso.rotation.x = 0.1

      anim.upperArmL.rotation.x = 0.2
      anim.upperArmL.position.y = shoulderY - Math.cos(0.2) * upperArmLength / 2
      anim.lowerArmL.rotation.x = -0.1
      anim.lowerArmL.position.y = shoulderY - upperArmLength - Math.cos(-0.1) * lowerArmLength / 2

      anim.upperArmR.rotation.x = 0.2
      anim.upperArmR.position.y = shoulderY - Math.cos(0.2) * upperArmLength / 2
      anim.lowerArmR.rotation.x = -0.1
      anim.lowerArmR.position.y = shoulderY - upperArmLength - Math.cos(-0.1) * lowerArmLength / 2

      // Dim ring
      anim.ring.scale.setScalar(0.6)
      ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.2
    } else {
      // Idle/paused - relaxed arms at sides
      const idleSway = Math.sin(anim.time * 0.8) * 0.05

      anim.upperArmL.rotation.x = -0.1 + idleSway
      anim.upperArmL.position.y = shoulderY - Math.cos(anim.upperArmL.rotation.x) * upperArmLength / 2
      anim.lowerArmL.rotation.x = -0.3
      anim.lowerArmL.position.y = shoulderY - upperArmLength - Math.cos(-0.3) * lowerArmLength / 2

      anim.upperArmR.rotation.x = -0.1 - idleSway
      anim.upperArmR.position.y = shoulderY - Math.cos(anim.upperArmR.rotation.x) * upperArmLength / 2
      anim.lowerArmR.rotation.x = -0.3
      anim.lowerArmR.position.y = shoulderY - upperArmLength - Math.cos(-0.3) * lowerArmLength / 2

      // Normal ring
      anim.ring.scale.setScalar(1)
      ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.6
    }

    // Update label position to follow head
    if (anim.labelSprite) {
      anim.labelSprite.position.x = anim.head.position.x
      anim.labelSprite.position.z = anim.head.position.z
      anim.labelSprite.position.y = anim.head.position.y + 0.18 * 2 + 0.3
    }
  })
}

// Clean up animations when avatar is removed
export function clearAvatarAnimation(employeeId: string): void {
  avatarAnimations.delete(employeeId)
}

export function buildOfficeScene(
  state: SceneState,
  quality: QualityPreset,
  template?: CharacterTemplate | null
): { group: THREE.Group; avatarMeshes: Map<string, THREE.Object3D>; labelSprites: Map<string, THREE.Sprite>; dispose: () => void } {
  const rootGroup = new THREE.Group()
  rootGroup.name = 'office-scene'

  const avatarMeshes = new Map<string, THREE.Object3D>()
  const labelSprites = new Map<string, THREE.Sprite>()

  for (const room of state.rooms) {
    rootGroup.add(buildRoom(room, quality, (state.theme ?? DEFAULT_THEME)))
  }

  for (const zone of state.zones) {
    rootGroup.add(buildZone(zone))
  }

  for (const desk of state.desks) {
    rootGroup.add(buildDesk(desk, quality, (state.theme ?? DEFAULT_THEME)))
  }

  for (const wall of state.walls ?? []) rootGroup.add(buildWall(wall, quality, (state.theme ?? DEFAULT_THEME)))
  for (const door of state.doors ?? []) rootGroup.add(buildDoor(door, (state.theme ?? DEFAULT_THEME)))

  for (const avatar of state.avatars) {
    const avatarGroup = buildAvatar(avatar, quality, template)
    rootGroup.add(avatarGroup)
    avatarMeshes.set(avatar.employeeId, avatarGroup)

    avatarGroup.traverse((child) => {
      if (child instanceof THREE.Sprite) {
        labelSprites.set(avatar.employeeId, child)
      }
    })
  }

  function dispose() {
    for (const avatar of state.avatars) clearAvatarAnimation(avatar.employeeId)
    const cachedGeometries = new Set(geometryCache.values())
    const cachedMaterials = new Set(materialCache.values())
    const cachedTextures = new Set<THREE.Texture>(textureCache.values())
    const disposed = new Set<object>()
    const disposeOnce = (r: { dispose: () => void } | null | undefined) => {
      if (r && !disposed.has(r)) { disposed.add(r); r.dispose() }
    }
    rootGroup.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        // Shared/cached geometry (incl. GLB clones) stays alive for reuse.
        if (!obj.userData.sharedGeometry && !cachedGeometries.has(obj.geometry)) {
          disposeOnce(obj.geometry)
        }
        for (const m of Array.isArray(obj.material) ? obj.material : [obj.material]) {
          if (!m || cachedMaterials.has(m)) continue
          // Per-room floor materials own a cloned texture; shared canvas
          // textures (screens/posters/windows) must survive.
          const map = (m as THREE.MeshLambertMaterial).map
          if (map && !cachedTextures.has(map)) disposeOnce(map)
          disposeOnce(m)
        }
      } else if (obj instanceof THREE.Sprite) {
        disposeOnce(obj.material?.map)
        disposeOnce(obj.material)
      }
    })
  }

  return { group: rootGroup, avatarMeshes, labelSprites, dispose }
}

export function updatePresenceColors(group: THREE.Group, state: SceneState): void {
  const avatarMap = new Map(state.avatars.map((a) => [a.employeeId, a]))

  group.traverse((obj) => {
    if (obj instanceof THREE.Mesh && obj.material && obj.material.name === 'presence') {
      const employeeId = obj.userData.employeeId
      const avatar = avatarMap.get(employeeId)
      if (avatar && obj.material instanceof THREE.Material) {
        (obj.material as THREE.MeshBasicMaterial).color.set(avatar.color)
      }
    } else if (obj instanceof THREE.Mesh && obj.material && Array.isArray(obj.material)) {
      for (const mat of obj.material) {
        if (mat.name === 'presence') {
          const employeeId = obj.userData.employeeId
          const avatar = avatarMap.get(employeeId)
          if (avatar) {
            mat.color.set(avatar.color)
          }
        }
      }
    } else if (obj instanceof THREE.Sprite && obj.material) {
      const employeeId = obj.userData.employeeId
      const avatar = avatarMap.get(employeeId)
      // Presence polls arrive often; only redraw the canvas when the
      // visible text actually changed.
      const labelKey = avatar ? `${avatar.name}\n${avatar.statusText}` : ''
      if (avatar && obj.userData.labelKey !== labelKey) {
        const oldTexture = obj.material.map
        const isArabic = containsArabic(avatar.name) || containsArabic(avatar.statusText)
        const newTexture = createLabelTexture(avatar.name, avatar.statusText, isArabic)
        if (newTexture) {
          obj.material.map = newTexture
          obj.material.needsUpdate = true
          obj.userData.labelKey = labelKey
          oldTexture?.dispose()
        }
      }
    }
  })
}