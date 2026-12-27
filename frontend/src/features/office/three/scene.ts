import * as THREE from 'three'
import type { SceneState, SceneRoom, SceneZone, SceneDesk, SceneAvatar, SceneWall, SceneDecor, QualityPreset, OfficeItemType } from '../layoutBridge'
import { WORLD_SCALE } from '../layoutBridge'
import { DEFAULT_THEME, type OfficeTheme } from '../../../api/office'
import {
  zoneKind, ZONE_KIND_COLORS, characterPalette,
  hashEmployeeId, walkCycle, pointAlongPath, MAX_WALKERS, type WalkPhase,
  strollTargetCell, strollAisleY, strollWanderCell,
} from '../../../components/officeHelpers'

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
        geom = new THREE.CylinderGeometry(dims[0] ?? 0.3, dims[1] ?? dims[0] ?? 0.3, dims[2] ?? 1, 8)
        break
      case 'sphere':
        geom = new THREE.SphereGeometry(dims[0] ?? 0.5, 10, 8)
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
  role: string,
  statusText: string,
  isArabic: boolean,
  statusColor = '#9ca3af',
): THREE.CanvasTexture | null {
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  const lines = [
    { text: name, font: '700 30px Inter, "IBM Plex Sans Arabic", system-ui, sans-serif', color: '#1e293b' },
    ...(role ? [{ text: role, font: '500 23px Inter, "IBM Plex Sans Arabic", system-ui, sans-serif', color: '#64748b' }] : []),
    ...(statusText && statusText !== role
      ? [{ text: statusText, font: '600 21px Inter, "IBM Plex Sans Arabic", system-ui, sans-serif', color: statusColor }] : []),
  ]
  let textWidth = 0
  for (const line of lines) {
    ctx.font = line.font
    textWidth = Math.max(textWidth, ctx.measureText(line.text).width)
  }
  const width = Math.ceil(textWidth) + 44
  const height = lines.length * 34 + 20
  canvas.width = width
  canvas.height = height
  ctx.fillStyle = 'rgba(255,255,255,0.96)'
  ctx.beginPath()
  ctx.roundRect(1, 1, width - 2, height - 2, 16)
  ctx.fill()
  ctx.strokeStyle = 'rgba(214,195,163,0.9)'
  ctx.lineWidth = 2
  ctx.stroke()
  ctx.fillStyle = statusColor
  ctx.beginPath(); ctx.arc(20, 27, 7, 0, 7); ctx.fill()
  ctx.direction = isArabic ? 'rtl' : 'ltr'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  lines.forEach((line, i) => {
    ctx.font = line.font
    ctx.fillStyle = line.color
    ctx.fillText(line.text, width / 2 + 8, 27 + i * 34)
  })
  const texture = new THREE.CanvasTexture(canvas)
  texture.needsUpdate = true
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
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
    c.fillStyle = '#f4eee1'; c.fillRect(0, 0, 256, 256)
    for (let row = 0; row < 4; row++) {
      const y = row * 64
      c.fillStyle = row % 2 ? '#efe6d4' : '#f8f3e8'; c.fillRect(0, y, 256, 64)
      c.strokeStyle = 'rgba(120,100,75,.28)'; c.lineWidth = 2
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
    g.addColorStop(0, occupied ? '#e0f2fe' : '#e2e8f0'); g.addColorStop(1, occupied ? '#ffffff' : '#cbd5e1')
    c.fillStyle = g; c.fillRect(0, 0, 256, 160)
    c.fillStyle = occupied ? '#38bdf8' : '#94a3b8'; c.fillRect(0, 0, 256, 22)
    ;['#f87171', '#fbbf24', '#34d399'].forEach((col, i) => { c.fillStyle = col; c.beginPath(); c.arc(14 + i * 18, 11, 5, 0, 7); c.fill() })
    c.fillStyle = 'rgba(255,255,255,.85)'; c.fillRect(70, 6, 110, 10)
    if (!occupied) return
    const cols = ['#2563eb', '#f97316', '#16a34a', '#9333ea', '#db2777']
    for (let i = 0; i < 7; i++) {
      c.fillStyle = cols[i % cols.length]; c.globalAlpha = 0.9
      c.fillRect(16 + (i % 3) * 16, 36 + i * 15, 56 + ((i * 41) % 120), 7)
    }
    c.globalAlpha = 1
    // little chart card bottom-right
    c.fillStyle = '#ffffff'; c.fillRect(168, 92, 72, 54)
    c.strokeStyle = '#e2e8f0'; c.strokeRect(168, 92, 72, 54)
    ;[18, 30, 24, 40].forEach((h, i) => { c.fillStyle = cols[i]; c.fillRect(178 + i * 15, 140 - h, 9, h) })
  })
}
/** Bright daylight window view: blue sky, sun, clouds, pale city. */
function daylightWindowTexture(): THREE.CanvasTexture {
  return canvasTexture('daylight-window', 512, 320, (c) => {
    const g = c.createLinearGradient(0, 0, 0, 320)
    g.addColorStop(0, '#a8d4e8'); g.addColorStop(0.55, '#dceef2'); g.addColorStop(1, '#fdf3d8')
    c.fillStyle = g; c.fillRect(0, 0, 512, 320)
    c.fillStyle = 'rgba(253,224,71,.45)'; c.beginPath(); c.arc(432, 58, 46, 0, 7); c.fill()
    c.fillStyle = '#fde047'; c.beginPath(); c.arc(432, 58, 30, 0, 7); c.fill()
    c.fillStyle = 'rgba(255,255,255,.95)'
    for (const [x, y, r] of [[90, 56, 30], [130, 48, 22], [270, 84, 24], [305, 76, 17], [60, 120, 18]] as const) {
      c.beginPath(); c.arc(x, y, r, 0, 7); c.fill()
      c.beginPath(); c.arc(x + r, y + 4, r * 0.7, 0, 7); c.fill()
    }
    // distant skyline, then nearer pale buildings with window grids
    for (let i = 0; i < 14; i++) {
      const w = 30 + ((i * 29) % 26), h = 70 + ((i * 53) % 90), x = i * 38 - 6
      c.fillStyle = i % 2 ? '#93c5fd' : '#a5c8f5'
      c.globalAlpha = 0.75; c.fillRect(x, 320 - h, w, h); c.globalAlpha = 1
    }
    for (let i = 0; i < 10; i++) {
      const w = 42 + ((i * 37) % 30), h = 46 + ((i * 61) % 70), x = i * 54 - 10
      c.fillStyle = ['#dbeafe', '#e0e7ff', '#fef3c7', '#e2e8f0'][i % 4]
      c.fillRect(x, 320 - h, w, h)
      c.fillStyle = 'rgba(56,189,248,.55)'
      for (let wy = 320 - h + 8; wy < 308; wy += 13)
        for (let wx = x + 6; wx < x + w - 8; wx += 13) c.fillRect(wx, wy, 7, 8)
    }
    c.fillStyle = '#86efac'; c.fillRect(0, 306, 512, 14)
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
  const floorMat = new THREE.MeshLambertMaterial({
    color: new THREE.Color(floorColor).lerp(new THREE.Color('#ffffff'), 0.55), map: floorTex,
  })
  const floor = new THREE.Mesh(floorGeom, floorMat)
  floor.position.set(room.centerX, 0.025, room.centerZ)
  floor.receiveShadow = quality !== 'low'
  floor.userData.employeeId = room.id
  group.add(floor)

  const wallHeight = 2.05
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

  const rightWallGeom = getGeometry({ type: 'box', params: `${wallThickness},1.15,${room.depth}` })
  const rightWall = new THREE.Mesh(rightWallGeom, wallMat)
  rightWall.position.set(room.centerX + room.width / 2 - wallThickness / 2, 0.575, room.centerZ)
  rightWall.castShadow = quality !== 'low'
  rightWall.receiveShadow = quality !== 'low'
  rightWall.userData.employeeId = room.id
  group.add(rightWall)

  // ---- Architecture only: big daylight windows (back + left). No
  // built-in decor; furniture appears only where the user placed it. ----
  const backZ = room.centerZ - room.depth / 2 + wallThickness
  const leftX = room.centerX - room.width / 2 + wallThickness
  group.add(box(room.width, 0.09, 0.03, '#ffffff', room.centerX, 0.045, backZ + 0.02))
  const winMat = sharedMaterial('tex:daylight-window',
    () => new THREE.MeshBasicMaterial({ map: daylightWindowTexture() }))
  const frameMat = getMaterial({ type: 'lambert', color: '#ffffff', transparent: false, opacity: 1 })
  // Back wall: a near-continuous band of tall windows with mullions.
  const winCount = Math.max(2, Math.min(5, Math.floor(room.width / 1.9)))
  const winW = (room.width * 0.88) / winCount
  for (let i = 0; i < winCount; i++) {
    const wx = room.centerX - room.width * 0.44 + winW * (i + 0.5)
    const frame = new THREE.Mesh(getGeometry({ type: 'box', params: `${winW},1.5,0.05` }), frameMat)
    frame.position.set(wx, 1.22, backZ + 0.03); group.add(frame)
    const glass = new THREE.Mesh(getGeometry({ type: 'plane', params: `${winW - 0.1},1.4` }), winMat)
    glass.position.set(wx, 1.22, backZ + 0.06); group.add(glass)
    group.add(box(0.04, 1.4, 0.02, '#ffffff', wx, 1.22, backZ + 0.07))
    group.add(box(winW - 0.1, 0.04, 0.02, '#ffffff', wx, 1.22, backZ + 0.07))
    group.add(box(winW, 0.05, 0.1, '#ffffff', wx, 0.45, backZ + 0.06)) // sill
  }
  // Left wall windows (rotated to face into the room).
  const leftCount = Math.max(1, Math.min(3, Math.floor(room.depth / 2)))
  const leftW = (room.depth * 0.8) / leftCount
  for (let i = 0; i < leftCount; i++) {
    const wz = room.centerZ - room.depth * 0.4 + leftW * (i + 0.5)
    const frame = new THREE.Mesh(getGeometry({ type: 'box', params: `0.05,1.5,${leftW}` }), frameMat)
    frame.position.set(leftX + 0.03, 1.22, wz); group.add(frame)
    const glass = new THREE.Mesh(getGeometry({ type: 'plane', params: `${leftW - 0.1},1.4` }), winMat)
    glass.rotation.y = Math.PI / 2
    glass.position.set(leftX + 0.06, 1.22, wz); group.add(glass)
    group.add(box(0.02, 1.4, 0.04, '#ffffff', leftX + 0.07, 1.22, wz))
    group.add(box(0.02, 0.04, leftW - 0.1, '#ffffff', leftX + 0.07, 1.22, wz))
  }
  return group
}

function buildZone(zone: SceneZone, quality: QualityPreset = 'low'): THREE.Group {
  const group = new THREE.Group()
  group.name = `zone-${zone.id}`
  const kind = zoneKind(zone)
  const zoneColor = zone.color || ZONE_KIND_COLORS[kind]
  const add = (m: THREE.Mesh) => {
    m.userData.employeeId = zone.id
    m.castShadow = quality !== 'low'
    m.receiveShadow = quality !== 'low'
    group.add(m)
    return m
  }
  const zb = (w: number, h: number, d: number, color: string, x: number, y: number, z: number) =>
    add(box(w, h, d, color, x, y, z))
  // Plain subtle zone floor + white border frame (no furniture).
  const floor = new THREE.Mesh(
    getGeometry({ type: 'box', params: `${zone.width},0.03,${zone.depth}` }),
    getMaterial({ type: 'lambert', color: zoneColor, transparent: true, opacity: 0.35 }),
  )
  floor.position.set(zone.centerX, 0.045, zone.centerZ)
  add(floor)
  const bw = 0.045
  zb(zone.width, 0.035, bw, '#ffffff', zone.centerX, 0.05, zone.centerZ - zone.depth / 2 + bw / 2)
  zb(zone.width, 0.035, bw, '#ffffff', zone.centerX, 0.05, zone.centerZ + zone.depth / 2 - bw / 2)
  zb(bw, 0.035, zone.depth, '#ffffff', zone.centerX - zone.width / 2 + bw / 2, 0.05, zone.centerZ)
  zb(bw, 0.035, zone.depth, '#ffffff', zone.centerX + zone.width / 2 - bw / 2, 0.05, zone.centerZ)

  const cx = zone.centerX, cz = zone.centerZ
  // Zone name plate floating at the back edge.
  const labelTexture = createLabelTexture(zone.name, '', '', containsArabic(zone.name), zoneColor)
  if (labelTexture) {
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
      map: labelTexture, transparent: true, depthTest: false,
    }))
    sprite.position.set(cx, 1.08, cz - zone.depth / 2 + 0.1)
    const aspect = labelTexture.image.width / labelTexture.image.height
    sprite.scale.set(0.56, 0.56 / aspect, 1)
    sprite.renderOrder = 9
    sprite.userData.employeeId = zone.id
    group.add(sprite)
  }
  return group
}


/**
 * Office chair for one desk: cushion seat, mesh back with headrest,
 * armrests, gas lift and a five-spoke caster base. Built with every
 * desk (assigned or empty) so employees always have a seat; the seated
 * avatar lines up with the seat centre (deskAvatarPosition).
 */
export function buildOfficeChair(
  x: number, z: number, quality: QualityPreset, ownerId?: string,
): THREE.Group {
  const group = new THREE.Group()
  group.name = 'desk-chair'
  const add = (m: THREE.Mesh) => {
    m.castShadow = quality !== 'low'
    m.receiveShadow = quality !== 'low'
    if (ownerId) m.userData.employeeId = ownerId
    group.add(m)
    return m
  }
  const cyl = (rTop: number, rBottom: number, h: number, color: string,
    px: number, py: number, pz: number) => {
    const m = new THREE.Mesh(
      getGeometry({ type: 'cylinder', params: `${rTop},${rBottom},${h}` }),
      getMaterial({ type: 'lambert', color, transparent: false, opacity: 1 }))
    m.position.set(px, py, pz)
    return add(m)
  }
  // Five spokes with casters, gas lift.
  for (let i = 0; i < 5; i++) {
    const angle = (i / 5) * Math.PI * 2 + 0.35
    const spoke = box(0.3, 0.035, 0.055, '#334155',
      x + Math.cos(angle) * 0.16, 0.055, z + Math.sin(angle) * 0.16)
    spoke.rotation.y = -angle
    add(spoke)
    const caster = new THREE.Mesh(getGeometry({ type: 'sphere', params: '0.04' }),
      getMaterial({ type: 'lambert', color: '#111827', transparent: false, opacity: 1 }))
    caster.position.set(x + Math.cos(angle) * 0.3, 0.04, z + Math.sin(angle) * 0.3)
    add(caster)
  }
  cyl(0.035, 0.045, 0.4, '#94a3b8', x, 0.26, z)
  cyl(0.09, 0.11, 0.05, '#475569', x, 0.45, z)
  // Seat cushion with a waterfall front edge.
  add(box(0.52, 0.09, 0.5, '#475569', x, 0.5, z))
  const waterfall = box(0.52, 0.07, 0.1, '#3b4a61', x, 0.47, z - 0.26)
  waterfall.rotation.x = 0.5
  add(waterfall)
  // Backrest: frame + lighter mesh panel + headrest, slight recline.
  const back = box(0.5, 0.62, 0.06, '#334155', x, 0.92, z + 0.29)
  back.rotation.x = -0.1
  add(back)
  const mesh = box(0.42, 0.52, 0.03, '#52657f', x, 0.92, z + 0.265)
  mesh.rotation.x = -0.1
  add(mesh)
  const headrest = box(0.28, 0.11, 0.06, '#1f2937', x, 1.3, z + 0.33)
  headrest.rotation.x = -0.1
  add(headrest)
  add(box(0.05, 0.22, 0.05, '#334155', x, 0.62, z + 0.27))
  // Armrests.
  for (const side of [-1, 1]) {
    add(box(0.05, 0.2, 0.05, '#1f2937', x + side * 0.3, 0.62, z + 0.12))
    add(box(0.07, 0.04, 0.36, '#111827', x + side * 0.3, 0.74, z + 0.02))
  }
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

  // Edge band under the top + a drawer unit on the right with handles.
  const band = box(desk.width - 0.04, 0.05, desk.depth - 0.04, '#cbb489',
    desk.centerX, 0.695, desk.centerZ)
  band.userData.employeeId = desk.id
  group.add(band)
  const drawerX = desk.centerX + desk.width / 2 - 0.24
  const drawer = box(0.4, 0.52, desk.depth - 0.16, '#e8dcc2',
    drawerX, 0.4, desk.centerZ)
  drawer.castShadow = quality !== 'low'
  drawer.receiveShadow = quality !== 'low'
  drawer.userData.employeeId = desk.id
  group.add(drawer)
  for (const dy of [0.55, 0.32]) {
    const handle = box(0.16, 0.025, 0.03, '#8a7550',
      drawerX, dy, desk.centerZ + (desk.depth - 0.16) / 2 + 0.015)
    handle.userData.employeeId = desk.id
    group.add(handle)
  }
  // Desk mat under keyboard/mouse.
  const mat = box(0.78, 0.012, 0.34, '#b8c4b0',
    desk.centerX - 0.02, 0.772, desk.centerZ + desk.depth / 2 - 0.22)
  mat.receiveShadow = quality !== 'low'
  mat.userData.employeeId = desk.id
  group.add(mat)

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
  const mug = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '0.04,0.035,0.09' }),
    getMaterial({ type: 'lambert', color: '#e8930c', transparent: false, opacity: 1 }))
  mug.position.set(desk.centerX + desk.width / 2 - 0.16, 0.825, desk.centerZ + 0.05)
  mug.castShadow = quality !== 'low'
  mug.userData.employeeId = desk.id
  group.add(mug)
  const notebook = box(0.22, 0.015, 0.3, '#ffffff',
    desk.centerX - desk.width / 2 + 0.2, 0.775, desk.centerZ + 0.08)
  notebook.rotation.y = 0.18
  notebook.userData.employeeId = desk.id
  group.add(notebook)
  // Every desk gets a chair on its open side, assigned or empty. The
  // seat centre matches deskAvatarPosition so a seated employee sits
  // in it instead of floating.
  group.add(buildOfficeChair(
    desk.centerX, desk.centerZ + desk.depth / 2 + 0.8 * WORLD_SCALE, quality, desk.id))
  return group
}


/** One user-placed decor piece. Calm proportions inside its footprint;
 *  nothing here exists unless the user added it from the catalog. */
function buildDecor(item: SceneDecor, quality: QualityPreset): THREE.Group {
  const group = new THREE.Group()
  group.name = `decor-${item.id}`
  const cx = item.centerX, cz = item.centerZ
  const w = item.width, d = item.depth
  const color = item.color || '#64748b'
  const add = (m: THREE.Mesh) => {
    m.castShadow = quality !== 'low'
    m.receiveShadow = quality !== 'low'
    group.add(m)
    return m
  }
  const cyl = (r: number, h: number, c: string, x: number, y: number, z: number) => {
    const m = new THREE.Mesh(getGeometry({ type: 'cylinder', params: `${r},${r},${h}` }),
      getMaterial({ type: 'lambert', color: c, transparent: false, opacity: 1 }))
    m.position.set(x, y, z)
    return add(m)
  }
  switch (item.kind) {
    case 'plant':
      group.add(buildPlant(cx, cz, Math.min(1.4, Math.min(w, d) / 0.7), quality))
      break
    case 'sofa': {
      const seatD = Math.max(0.35, d - 0.18)
      add(box(w - 0.1, 0.3, seatD, color, cx, 0.28, cz))
      add(box(w - 0.1, 0.45, 0.14, '#475569', cx, 0.55, cz + seatD / 2))
      add(box(0.14, 0.5, seatD + 0.08, '#475569', cx - w / 2 + 0.09, 0.42, cz))
      add(box(0.14, 0.5, seatD + 0.08, '#475569', cx + w / 2 - 0.09, 0.42, cz))
      for (const f of [-0.25, 0.25])
        add(box(w * 0.36, 0.1, seatD * 0.7, '#e2e8f0', cx + f * w, 0.47, cz - 0.03))
      break
    }
    case 'table': {
      const top = cyl(Math.min(w, d) * 0.46, 0.06, '#ffffff', cx, 0.7, cz)
      top.scale.set(w / Math.max(d, 0.01), 1, 1)
      cyl(0.05, 0.68, '#94a3b8', cx, 0.34, cz)
      cyl(0.3, 0.04, '#cbd5e1', cx, 0.02, cz)
      break
    }
    case 'rug': {
      const rug = new THREE.Mesh(
        getGeometry({ type: 'box', params: `${w - 0.08},0.02,${d - 0.08}` }),
        getMaterial({ type: 'lambert', color, transparent: true, opacity: 0.45 }),
      )
      rug.position.set(cx, 0.06, cz)
      rug.receiveShadow = quality !== 'low'
      group.add(rug)
      break
    }
    case 'lamp': {
      cyl(0.14, 0.04, '#475569', cx, 0.02, cz)
      add(box(0.04, 1.35, 0.04, '#475569', cx, 0.7, cz))
      const shade = new THREE.Mesh(getGeometry({ type: 'cylinder', params: '0.14,0.2,0.28' }),
        sharedMaterial('basic:floor-lamp-shade', () => new THREE.MeshBasicMaterial({ color: '#fcd34d' })))
      shade.position.set(cx, 1.48, cz)
      group.add(shade)
      break
    }
    case 'shelf': {
      add(box(w - 0.06, 1.5, Math.max(0.24, d - 0.06), color, cx, 0.75, cz))
      const bookColors = ['#2563eb', '#dc2626', '#16a34a', '#eab308', '#9333ea']
      const count = Math.max(3, Math.floor(w / 0.16))
      for (let i = 0; i < count; i++) {
        const bx = cx - w / 2 + 0.14 + i * ((w - 0.28) / count)
        add(box(0.09, 0.34, 0.05, bookColors[i % bookColors.length], bx, 1.12, cz + Math.max(0.24, d - 0.06) / 2 + 0.01))
        add(box(0.09, 0.3, 0.05, bookColors[(i + 2) % bookColors.length], bx, 0.62, cz + Math.max(0.24, d - 0.06) / 2 + 0.01))
      }
      break
    }
    case 'board': {
      add(box(w - 0.06, 1.05, 0.05, '#ffffff', cx, 1.15, cz))
      add(box(w * 0.42, 0.06, 0.02, '#38bdf8', cx - w * 0.2, 1.32, cz + 0.04))
      add(box(w * 0.3, 0.06, 0.02, '#f97316', cx - w * 0.26, 1.12, cz + 0.04))
      add(box(0.05, 0.65, 0.05, '#64748b', cx - w / 2 + 0.18, 0.32, cz))
      add(box(0.05, 0.65, 0.05, '#64748b', cx + w / 2 - 0.18, 0.32, cz))
      break
    }
    case 'chair': {
      add(box(0.46, 0.08, 0.44, color, cx, 0.46, cz))
      add(box(0.46, 0.55, 0.07, '#334155', cx, 0.8, cz + 0.22))
      cyl(0.035, 0.44, '#64748b', cx, 0.22, cz)
      cyl(0.24, 0.04, '#475569', cx, 0.02, cz)
      break
    }
  }
  return group
}

function buildWall(wall: SceneWall, quality: QualityPreset, theme: OfficeTheme): THREE.Group {
  const group = new THREE.Group()
  group.name = `wall-${wall.id}`
  const h = 1.15
  const mesh = new THREE.Mesh(
    getGeometry({ type: 'box', params: `${Math.min(wall.width, wall.width > wall.depth ? wall.width : 0.16)},${h},${Math.min(wall.depth, wall.depth >= wall.width ? wall.depth : 0.16)}` }),
    // Slightly deeper than the near-white outer walls so partitions read.
    getMaterial({ type: 'lambert', color: '#cfdfef', transparent: false, opacity: 1 }),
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
  /** GLB character root (moved while walking); null on procedural fallback */
  character: THREE.Object3D | null
  /** Procedural body root in local coords (moved while walking) */
  body: THREE.Group | null
  head: THREE.Mesh | null
  armL: THREE.Group | null
  armR: THREE.Group | null
  legL: THREE.Group | null
  legR: THREE.Group | null
  seatedLegs: THREE.Group | null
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
  walkPhase: WalkPhase
  facing: number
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
  ring.position.set(avatar.x, 0.065, ringZ)
  ring.userData.employeeId = avatar.employeeId
  group.add(ring)

  const isArabic = containsArabic(avatar.name) || containsArabic(avatar.title)
  const labelTexture = createLabelTexture(avatar.name, avatar.title, avatar.statusText, isArabic, avatar.color)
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
    const spriteWidth = 0.54
    sprite.scale.set(spriteWidth, spriteWidth / aspect, 1)
    sprite.renderOrder = 10
    sprite.userData.employeeId = avatar.employeeId
    sprite.userData.labelTexture = labelTexture
    sprite.userData.labelKey = `${avatar.name}\n${avatar.title}\n${avatar.statusText}`
    group.add(sprite)
    labelSprite = sprite
  }
  return { ring, labelSprite }
}

function buildAvatar(avatar: SceneAvatar, quality: QualityPreset, template?: CharacterTemplate | null): THREE.Group {
  const group = new THREE.Group()
  group.name = `avatar-${avatar.employeeId}`
  group.userData.employeeId = avatar.employeeId
  group.userData.deskId = avatar.deskId

  // Position: avatar.x, avatar.z is the chair seat centre at the desk
  // (from deskAvatarPosition); the desk itself carries the chair.

  // The chair belongs to the desk (buildDesk adds one to every desk,
  // empty or occupied); the avatar only carries an empty anchor group
  // so walk animations can leave the chair behind at the desk.
  const seatZ = avatar.z
  const chairGroup = new THREE.Group()
  chairGroup.name = 'chair'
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

    const labelY = 1.78 // above the seated head, clear of the desk lamp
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
      group, chair: chairGroup, character, body: null, head: null,
      armL: null, armR: null, legL: null, legR: null, seatedLegs: null,
      mixer, actions, currentClip,
      ring, status: avatar.status, time: 0,
      baseX: avatar.x, baseZ: avatar.z, labelY, labelSprite,
      walkPhase: 'seated', facing: Math.PI,
    })
    return group
  }

  // ---- PROCEDURAL CHARACTER (local coords, origin at feet) ----
  // Seated proportions match the chair/desk; standing/walking raises the
  // body group and swaps bent seated legs for swinging straight legs.
  const pal = characterPalette(avatar.employeeId)
  const body = new THREE.Group()
  body.name = 'body'
  body.position.set(avatar.x, 0, avatar.z)
  const part = (m: THREE.Mesh, x: number, y: number, z: number) => {
    m.position.set(x, y, z)
    m.castShadow = quality !== 'low'
    m.receiveShadow = quality !== 'low'
    m.userData.employeeId = avatar.employeeId
    body.add(m)
    return m
  }
  const mat = (color: string, name?: string) => {
    const m = getMaterial({ type: 'lambert', color, transparent: false, opacity: 1 })
    if (name) m.name = name
    return m
  }
  const mesh = (geom: string, params: string, color: string, name?: string) =>
    new THREE.Mesh(getGeometry({ type: geom, params }), mat(color, name))

  // Torso: tapered, shirt colour, white collar V.
  const torso = part(mesh('cylinder', '0.185,0.155,0.56', pal.shirt, 'shirt'), 0, 0.82, 0)
  torso.scale.z = 0.78
  const collar = part(mesh('box', '0.14,0.1,0.03', '#ffffff'), 0, 1.06, -0.13)
  collar.rotation.x = 0.25
  part(mesh('cylinder', '0.05,0.055,0.09', pal.skin, 'skin'), 0, 1.13, 0) // neck

  // Head with ears, nose, eyes, brows and a hair style.
  const head = part(mesh('sphere', '0.155', pal.skin, 'skin'), 0, 1.3, 0)
  head.scale.set(0.92, 1.05, 0.96)
  part(mesh('sphere', '0.035', pal.skin), -0.145, 1.3, 0)
  part(mesh('sphere', '0.035', pal.skin), 0.145, 1.3, 0)
  part(mesh('sphere', '0.028', pal.skin), 0, 1.27, -0.15) // nose (faces -Z)
  for (const side of [-1, 1]) {
    part(mesh('sphere', '0.02', '#1f2937'), side * 0.055, 1.33, -0.14)
    const brow = part(mesh('box', '0.055,0.012,0.012', pal.hair), side * 0.055, 1.375, -0.145)
    brow.rotation.z = -side * 0.15
  }
  const mouth = part(mesh('box', '0.055,0.012,0.012', '#9a3412'), 0, 1.215, -0.145)
  mouth.rotation.z = 0
  const hairCap = part(mesh('sphere', '0.163', pal.hair, 'hair'), 0, 1.345, 0.018)
  hairCap.scale.set(0.96, 0.92, 1)
  if (pal.hairStyle === 1) { // long hair
    part(mesh('box', '0.07,0.34,0.2', pal.hair), -0.15, 1.16, 0.03)
    part(mesh('box', '0.07,0.34,0.2', pal.hair), 0.15, 1.16, 0.03)
    part(mesh('box', '0.3,0.36,0.07', pal.hair), 0, 1.17, 0.13)
  } else if (pal.hairStyle === 2) { // bun + glasses
    part(mesh('sphere', '0.07', pal.hair), 0, 1.5, 0.07)
    for (const side of [-1, 1]) {
      const lens = part(mesh('ring', '', '#1f2937'), side * 0.058, 1.33, -0.155)
      lens.scale.setScalar(0.16)
    }
  } else if (pal.hairStyle === 3) { // beard
    const beard = part(mesh('sphere', '0.13', pal.hair), 0, 1.21, -0.045)
    beard.scale.set(0.95, 0.85, 0.9)
  }

  // Arms pivot at the shoulder: sleeve (shirt) + forearm (skin) + hand.
  const buildArm = (side: 1 | -1) => {
    const armGroup = new THREE.Group()
    armGroup.position.set(side * 0.21, 1.04, 0)
    armGroup.userData.employeeId = avatar.employeeId
    const upper = mesh('cylinder', '0.055,0.048,0.3', pal.shirt, 'shirt')
    upper.position.set(side * 0.02, -0.14, 0)
    const fore = mesh('cylinder', '0.045,0.04,0.27', pal.skin, 'skin')
    fore.position.set(side * 0.03, -0.4, -0.03)
    fore.rotation.x = -0.35
    const hand = mesh('sphere', '0.05', pal.skin, 'skin')
    hand.position.set(side * 0.035, -0.53, -0.08)
    for (const m of [upper, fore, hand]) {
      m.castShadow = quality !== 'low'
      m.userData.employeeId = avatar.employeeId
      armGroup.add(m)
    }
    body.add(armGroup)
    return armGroup
  }
  const armL = buildArm(-1)
  const armR = buildArm(1)

  // Standing/walking legs pivot at the hip; seated legs are bent.
  const buildLeg = (side: 1 | -1) => {
    const legGroup = new THREE.Group()
    legGroup.position.set(side * 0.09, 0.8, 0)
    legGroup.userData.employeeId = avatar.employeeId
    const legMesh = mesh('cylinder', '0.07,0.055,0.74', pal.pants, 'pants')
    legMesh.position.set(0, -0.37, 0)
    const shoe = mesh('box', '0.11,0.07,0.24', pal.shoes)
    shoe.position.set(0, -0.77, -0.04)
    const sole = mesh('box', '0.115,0.025,0.25', '#ffffff')
    sole.position.set(0, -0.805, -0.04)
    for (const m of [legMesh, shoe, sole]) {
      m.castShadow = quality !== 'low'
      m.userData.employeeId = avatar.employeeId
      legGroup.add(m)
    }
    legGroup.visible = false
    body.add(legGroup)
    return legGroup
  }
  const legL = buildLeg(-1)
  const legR = buildLeg(1)
  const seatedLegs = new THREE.Group()
  seatedLegs.userData.employeeId = avatar.employeeId
  for (const side of [-1, 1] as const) {
    const thigh = mesh('cylinder', '0.075,0.065,0.34', pal.pants, 'pants')
    thigh.position.set(side * 0.1, 0.5, -0.16)
    thigh.rotation.x = Math.PI / 2 - 0.12
    const shin = mesh('cylinder', '0.058,0.048,0.44', pal.pants, 'pants')
    shin.position.set(side * 0.1, 0.26, -0.31)
    const shoe = mesh('box', '0.11,0.07,0.24', pal.shoes)
    shoe.position.set(side * 0.1, 0.045, -0.36)
    for (const m of [thigh, shin, shoe]) {
      m.castShadow = quality !== 'low'
      m.userData.employeeId = avatar.employeeId
      seatedLegs.add(m)
    }
  }
  body.add(seatedLegs)
  group.add(body)

  const labelY = 1.68
  const { ring, labelSprite } = addRingAndLabel(group, avatar, avatar.z, labelY)
  avatarAnimations.set(avatar.employeeId, {
    group, chair: chairGroup, character: null, body, head,
    armL, armR, legL, legR, seatedLegs,
    mixer: null, actions: new Map(), currentClip: '',
    ring, status: avatar.status, time: 0,
    baseX: avatar.x, baseZ: avatar.z, labelY, labelSprite,
    walkPhase: 'seated', facing: Math.PI,
  })
  return group
}

// Animation update - call in the render loop. Working employees stay
// seated typing; idle employees (capped) stroll desk -> zone -> desk on
// a calm deterministic cycle. No per-frame React state; positions are
// written straight to three.js objects.
export function updateAvatarAnimations(deltaTime: number, state: SceneState): void {
  const avatarMap = new Map(state.avatars.map((a) => [a.employeeId, a]))
  const prefersReduced = typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const now = performance.now() / 1000

  // Who may stroll: idle/paused, capped, deterministic order.
  const walkers = new Set(
    state.avatars
      .filter((a) => a.status === 'idle' || a.status === 'paused')
      .map((a) => a.employeeId)
      .sort((a, b) => hashEmployeeId(a) - hashEmployeeId(b))
      .slice(0, MAX_WALKERS),
  )
  const perZone = new Map<string, string[]>()
  if (state.zones.length > 0) {
    for (const id of walkers) {
      const zone = state.zones[hashEmployeeId(id) % state.zones.length]
      perZone.set(zone.id, [...(perZone.get(zone.id) ?? []), id])
    }
  }

  avatarAnimations.forEach((anim, employeeId) => {
    const avatar = avatarMap.get(employeeId)
    if (!avatar) return
    anim.time += deltaTime
    anim.status = avatar.status
    const isWorking = avatar.status === 'working'
    const isWaiting = avatar.status === 'waiting_approval'
    const isBlocked = avatar.status === 'blocked'

    // --- stroll target / path (waypoints via an aisle in front of desks) ---
    let phase: WalkPhase = 'seated'
    let pos = { x: anim.baseX, y: anim.baseZ }
    let dir = { x: 0, y: -1 }
    const strollZone = !prefersReduced && walkers.has(employeeId) && state.zones.length > 0
      ? state.zones[hashEmployeeId(employeeId) % state.zones.length] : null
    if (strollZone) {
      const group = perZone.get(strollZone.id) ?? [employeeId]
      const slot = group.indexOf(employeeId)
      // Same stroll geometry as 2D, defined in cells (officeHelpers).
      const zoneCell = {
        x: strollZone.centerX / WORLD_SCALE - strollZone.width / WORLD_SCALE / 2,
        y: strollZone.centerZ / WORLD_SCALE - strollZone.depth / WORLD_SCALE / 2,
        w: strollZone.width / WORLD_SCALE,
        h: strollZone.depth / WORLD_SCALE,
      }
      const targetCell = strollTargetCell(zoneCell, slot, group.length)
      const target = { x: targetCell.x * WORLD_SCALE, y: targetCell.y * WORLD_SCALE }
      const home = { x: anim.baseX, y: anim.baseZ }
      const aisleY = strollAisleY(home.y / WORLD_SCALE, targetCell.y) * WORLD_SCALE
      const path = [home, { x: home.x, y: aisleY }, { x: target.x, y: aisleY }, target]
      const cycle = walkCycle(employeeId, now)
      phase = cycle.phase
      if (phase === 'to' || phase === 'back') {
        const pt = pointAlongPath(path, phase === 'to' ? cycle.progress : 1 - cycle.progress)
        pos = { x: pt.x, y: pt.y }
        dir = phase === 'to' ? { x: pt.dx, y: pt.dy } : { x: -pt.dx, y: -pt.dy }
      } else if (phase === 'at') {
        // Linger: small slow wander around the slot, facing the room.
        // Same wander offset (cells) as the 2D view.
        const wander = strollWanderCell(employeeId, now)
        const a = now * 0.6 + hashEmployeeId(employeeId)
        pos = { x: target.x + wander.x * WORLD_SCALE, y: target.y + wander.y * WORLD_SCALE }
        dir = { x: Math.cos(a), y: -Math.sin(a) }
      }
    }
    const walking = phase === 'to' || phase === 'back'
    const standing = phase !== 'seated'

    // Facing: model faces +Z unrotated; seated faces the monitor (-Z).
    const targetFacing = standing ? Math.atan2(dir.x, dir.y) : Math.PI
    let delta = targetFacing - anim.facing
    while (delta > Math.PI) delta -= Math.PI * 2
    while (delta < -Math.PI) delta += Math.PI * 2
    anim.facing += delta * Math.min(1, deltaTime * 6)

    // Ring + label follow the employee; chair stays at the desk.
    anim.ring.position.x = pos.x
    anim.ring.position.z = pos.y
    if (anim.labelSprite) {
      anim.labelSprite.position.set(pos.x, anim.labelY + (standing ? 0.28 : 0), pos.y)
    }
    if (isWaiting) {
      const pulse = Math.sin(anim.time * 2.5) * 0.15 + 0.85
      anim.ring.scale.setScalar(0.8 + pulse * 0.4)
      ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.3 + pulse * 0.3
    } else if (isBlocked) {
      anim.ring.scale.setScalar(0.6)
      ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.2
    } else {
      anim.ring.scale.setScalar(1)
      ;(anim.ring.material as THREE.MeshBasicMaterial).opacity = 0.55
    }

    // --- GLB character ---
    if (anim.mixer && anim.character) {
      anim.character.position.set(pos.x, 0, pos.y)
      anim.character.rotation.y = anim.facing
      const clip = standing ? 'walk' : clipForStatus(avatar.status)
      if (clip !== anim.currentClip) {
        const next = anim.actions.get(clip) ?? anim.actions.get('idle')
        const prev = anim.actions.get(anim.currentClip)
        if (next) {
          next.reset().play()
          if (prev && prev !== next) prev.crossFadeTo(next, 0.3, false)
          anim.currentClip = clip
        }
      }
      const action = anim.actions.get(anim.currentClip)
      if (action) action.timeScale = phase === 'at' ? 0.45 : isBlocked || avatar.status === 'paused' && !standing ? 0.5 : 1
      if (!prefersReduced) anim.mixer.update(deltaTime)
      anim.walkPhase = phase
      return
    }

    // --- Procedural fallback ---
    if (!anim.body) return
    anim.body.position.set(pos.x, 0, pos.y)
    anim.body.rotation.y = anim.facing - Math.PI // built facing -Z
    if (anim.legL && anim.legR && anim.seatedLegs) {
      anim.legL.visible = anim.legR.visible = standing
      anim.seatedLegs.visible = !standing
      const swing = walking && !prefersReduced ? Math.sin(now * 7 + hashEmployeeId(employeeId)) * 0.55 : 0
      anim.legL.rotation.x = swing
      anim.legR.rotation.x = -swing
      if (anim.armL && anim.armR) {
        if (walking) {
          anim.armL.rotation.x = -swing * 0.8
          anim.armR.rotation.x = swing * 0.8
        } else if (phase === 'at') {
          const sway = Math.sin(now * 1.6 + hashEmployeeId(employeeId)) * 0.12
          anim.armL.rotation.x = sway
          anim.armR.rotation.x = -sway
        }
      }
      if (walking && !prefersReduced)
        anim.body.position.y += Math.abs(Math.cos(now * 7 + hashEmployeeId(employeeId))) * 0.035
    }
    if (prefersReduced || standing) { anim.walkPhase = phase; return }
    // Seated poses.
    if (anim.head) {
      const bob = isWorking ? Math.sin(anim.time * 3) * 0.012 : Math.sin(anim.time * 1.2) * 0.007
      anim.head.position.y = 1.3 + bob - (isBlocked ? 0.045 : 0)
      anim.head.rotation.x = isBlocked ? 0.22 : 0
    }
    if (anim.armL && anim.armR) {
      if (isWorking) {
        const t = Math.sin(anim.time * 6) * 0.16
        anim.armL.rotation.x = -0.85 + t
        anim.armR.rotation.x = -0.85 - t
      } else if (isWaiting) {
        anim.armR.rotation.x = -2.7 + Math.sin(anim.time * 5) * 0.25
        anim.armL.rotation.x = -0.15
      } else if (isBlocked) {
        anim.armL.rotation.x = 0.18
        anim.armR.rotation.x = 0.18
      } else {
        const sway = Math.sin(anim.time * 0.9) * 0.05
        anim.armL.rotation.x = -0.25 + sway
        anim.armR.rotation.x = -0.25 - sway
      }
    }
    anim.walkPhase = phase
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

  // Tag every item group with its layout identity so 3D picking/dragging
  // edits the same layout document the 2D view edits.
  const tag = (group: THREE.Group, type: OfficeItemType, id: string) => {
    group.userData.officeItem = { type, id }
    rootGroup.add(group)
  }
  for (const room of state.rooms) {
    tag(buildRoom(room, quality, (state.theme ?? DEFAULT_THEME)), 'room', room.id)
  }

  for (const zone of state.zones) {
    tag(buildZone(zone, quality), 'zone', zone.id)
  }

  for (const desk of state.desks) {
    tag(buildDesk(desk, quality, (state.theme ?? DEFAULT_THEME)), 'desk', desk.id)
  }

  for (const item of state.decor ?? []) tag(buildDecor(item, quality), 'decor', item.id)
  for (const wall of state.walls ?? []) tag(buildWall(wall, quality, (state.theme ?? DEFAULT_THEME)), 'wall', wall.id)
  for (const door of state.doors ?? []) tag(buildDoor(door, (state.theme ?? DEFAULT_THEME)), 'door', door.id)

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
      const labelKey = avatar ? `${avatar.name}\n${avatar.title}\n${avatar.statusText}` : ''
      if (avatar && obj.userData.labelKey !== labelKey) {
        const oldTexture = obj.material.map
        const isArabic = containsArabic(avatar.name) || containsArabic(avatar.title)
        const newTexture = createLabelTexture(avatar.name, avatar.title, avatar.statusText, isArabic, avatar.color)
        if (newTexture) {
          obj.material.map = newTexture
          obj.material.needsUpdate = true
          const aspect = newTexture.image.width / newTexture.image.height
          obj.scale.set(0.62, 0.62 / aspect, 1)
          obj.userData.labelKey = labelKey
          oldTexture?.dispose()
        }
      }
    }
  })
}