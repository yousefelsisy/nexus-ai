import * as THREE from 'three'
import type { SceneState, SceneRoom, SceneZone, SceneDesk, SceneAvatar, QualityPreset } from '../layoutBridge'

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
        geom = new THREE.RingGeometry(0.42, 0.62, 20)
        break
      case 'plane':
        geom = new THREE.PlaneGeometry(dims[0] ?? 1, dims[1] ?? 1)
        break
    }
    if (geom) geometryCache.set(cacheKey, geom)
  }
  return geom!.clone()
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
  return mat!.clone()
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
  const fontSize = 18
  const lineHeight = fontSize + 4
  ctx.font = `${fontSize}px system-ui, sans-serif`
  ctx.direction = isArabic ? 'rtl' : 'ltr'

  const nameWidth = ctx.measureText(name).width
  const statusWidth = ctx.measureText(statusText).width
  const textWidth = Math.max(nameWidth, statusWidth)
  const width = textWidth + padding * 2
  const height = lineHeight * 2 + padding * 2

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
  ctx.fillText(statusText, width / 2, lineHeight * 1.5 + padding)

  const texture = new THREE.CanvasTexture(canvas)
  texture.needsUpdate = true
  return texture
}

function containsArabic(text: string): boolean {
  return /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/.test(text)
}

function buildRoom(room: SceneRoom, quality: QualityPreset): THREE.Group {
  const group = new THREE.Group()
  group.name = `room-${room.id}`

  const floorGeom = getGeometry({ type: 'box', params: `${room.width},0.05,${room.depth}` })
  const floorColor = '#dbe4f0'
  const floorMat = getMaterial({ type: 'lambert', color: floorColor, transparent: false, opacity: 1 })
  const floor = new THREE.Mesh(floorGeom, floorMat)
  floor.position.set(room.centerX, 0.025, room.centerZ)
  floor.receiveShadow = quality !== 'low'
  floor.userData.employeeId = room.id
  group.add(floor)

  const wallHeight = 1.2
  const wallThickness = 0.15
  const wallColor = '#8fa3bf'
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

function buildDesk(desk: SceneDesk, quality: QualityPreset): THREE.Group {
  const group = new THREE.Group()
  group.name = `desk-${desk.id}`

  const topHeight = 0.08
  const topGeom = getGeometry({ type: 'box', params: `${desk.width},${topHeight},${desk.depth}` })
  const topMat = getMaterial({ type: 'lambert', color: '#b07d4f', transparent: false, opacity: 1 })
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

  if (desk.employeeId) {
    const monitorGeom = getGeometry({ type: 'box', params: '1.1,0.7,0.07' })
    const monitorMat = getMaterial({ type: 'lambert', color: '#1f2937', transparent: false, opacity: 1 })
    const monitor = new THREE.Mesh(monitorGeom, monitorMat)
    monitor.position.set(desk.centerX, 0.8 + 0.35, desk.centerZ - desk.depth / 2 + 0.35)
    monitor.castShadow = quality !== 'low'
    monitor.receiveShadow = quality !== 'low'
    monitor.userData.employeeId = desk.id
    group.add(monitor)

    const monitorBaseGeom = getGeometry({ type: 'box', params: '0.12,0.04,0.1' })
    const monitorBase = new THREE.Mesh(monitorBaseGeom, monitorMat)
    monitorBase.position.set(desk.centerX, 0.82, desk.centerZ - desk.depth / 2 + 0.38)
    monitorBase.userData.employeeId = desk.id
    group.add(monitorBase)
  }

  return group
}

interface AvatarAnimationData {
  group: THREE.Group
  chair: THREE.Group
  torso: THREE.Mesh
  head: THREE.Mesh
  upperArmL: THREE.Mesh
  lowerArmL: THREE.Mesh
  upperArmR: THREE.Mesh
  lowerArmR: THREE.Mesh
  ring: THREE.Mesh
  status: string
  time: number
  baseX: number
  baseZ: number
  labelSprite: THREE.Sprite | null
}

const avatarAnimations = new Map<string, AvatarAnimationData>()

function buildAvatar(avatar: SceneAvatar, quality: QualityPreset): THREE.Group {
  const group = new THREE.Group()
  group.name = `avatar-${avatar.employeeId}`
  group.userData.employeeId = avatar.employeeId

  // Position: avatar.x, avatar.z is at desk position (from deskAvatarPosition)
  // Character sits at desk height ~0.72 + seat height
  const seatHeight = 0.45
  const deskSurfaceY = 0.72 + 0.04 // desk top + small gap
  const hipY = deskSurfaceY - 0.05 // slightly below desk surface

  // ---- CHAIR ----
  const chairGroup = new THREE.Group()
  chairGroup.name = 'chair'

  // Seat
  const seatGeom = getGeometry({ type: 'box', params: '0.5,0.06,0.5' })
  const seatMat = getMaterial({ type: 'lambert', color: '#3d3d3d', transparent: false, opacity: 1 })
  const seat = new THREE.Mesh(seatGeom, seatMat)
  seat.position.set(avatar.x, seatHeight + 0.03, avatar.z)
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
    leg.position.set(avatar.x + lx, seatHeight / 2, avatar.z + lz)
    leg.castShadow = quality !== 'low'
    leg.receiveShadow = quality !== 'low'
    leg.userData.employeeId = avatar.employeeId
    chairGroup.add(leg)
  }

  // Chair back
  const backGeom = getGeometry({ type: 'box', params: '0.5,0.55,0.04' })
  const back = new THREE.Mesh(backGeom, seatMat)
  back.position.set(avatar.x, seatHeight + 0.3, avatar.z - 0.27)
  back.castShadow = quality !== 'low'
  back.receiveShadow = quality !== 'low'
  back.userData.employeeId = avatar.employeeId
  chairGroup.add(back)

  group.add(chairGroup)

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

  // ---- STATUS RING ----
  const ringGeom = getGeometry({ type: 'ring', params: '' })
  const ringMat = getMaterial({ type: 'basic', color: avatar.color, transparent: true, opacity: 0.6 })
  ringMat.name = 'presence'
  const ring = new THREE.Mesh(ringGeom, ringMat)
  ring.rotation.x = -Math.PI / 2
  ring.position.set(avatar.x, 0.02, avatar.z)
  ring.userData.employeeId = avatar.employeeId
  group.add(ring)

  // ---- LABEL ----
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
    const labelHeight = hipY + torsoHeight + headRadius * 2 + 0.75
    sprite.position.set(avatar.x, labelHeight, avatar.z)
    const aspect = labelTexture.image.width / labelTexture.image.height
    const spriteWidth = 1.35
    sprite.scale.set(spriteWidth, spriteWidth / aspect, 1)
    sprite.renderOrder = 10
    sprite.userData.employeeId = avatar.employeeId
    sprite.userData.labelTexture = labelTexture
    group.add(sprite)
    labelSprite = sprite
  }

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
    ring,
    status: avatar.status,
    time: 0,
    baseX: avatar.x,
    baseZ: avatar.z,
    labelSprite,
  }
  avatarAnimations.set(avatar.employeeId, animData)

  return group
}

// Procedural animation update - call this in the render loop
export function updateAvatarAnimations(deltaTime: number, state: SceneState): void {
  const avatarMap = new Map(state.avatars.map((a) => [a.employeeId, a]))

  avatarAnimations.forEach((anim, employeeId) => {
    const avatar = avatarMap.get(employeeId)
    if (!avatar) return

    anim.time += deltaTime
    anim.status = avatar.status

    const isWorking = avatar.status === 'working'
    const isWaiting = avatar.status === 'waiting_approval'
    const isBlocked = avatar.status === 'blocked'
    const isIdle = avatar.status === 'idle' || avatar.status === 'paused'

    // Reduce motion check
    const prefersReduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) return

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
  quality: QualityPreset
): { group: THREE.Group; avatarMeshes: Map<string, THREE.Object3D>; labelSprites: Map<string, THREE.Sprite>; dispose: () => void } {
  const rootGroup = new THREE.Group()
  rootGroup.name = 'office-scene'

  const avatarMeshes = new Map<string, THREE.Object3D>()
  const labelSprites = new Map<string, THREE.Sprite>()

  for (const room of state.rooms) {
    rootGroup.add(buildRoom(room, quality))
  }

  for (const zone of state.zones) {
    rootGroup.add(buildZone(zone))
  }

  for (const desk of state.desks) {
    rootGroup.add(buildDesk(desk, quality))
  }

  for (const avatar of state.avatars) {
    const avatarGroup = buildAvatar(avatar, quality)
    rootGroup.add(avatarGroup)
    avatarMeshes.set(avatar.employeeId, avatarGroup)

    avatarGroup.traverse((child) => {
      if (child instanceof THREE.Sprite) {
        labelSprites.set(avatar.employeeId, child)
      }
    })
  }

  function dispose() {
    rootGroup.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.geometry?.dispose()
        if (Array.isArray(obj.material)) {
          obj.material.forEach((m) => m.dispose())
        } else {
          obj.material?.dispose()
        }
      } else if (obj instanceof THREE.Sprite) {
        obj.material?.map?.dispose()
        obj.material?.dispose()
      }
    })
    geometryCache.clear()
    materialCache.clear()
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
      if (avatar) {
        const oldTexture = obj.material.map
        const isArabic = containsArabic(avatar.name) || containsArabic(avatar.statusText)
        const newTexture = createLabelTexture(avatar.name, avatar.statusText, isArabic)
        if (newTexture) {
          obj.material.map = newTexture
          obj.material.needsUpdate = true
          oldTexture?.dispose()
        }
      }
    }
  })
}