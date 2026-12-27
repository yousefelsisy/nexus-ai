import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import {
  buildSceneState,
  layoutBounds,
  labelsToShow,
  cameraFrameForBounds,
  itemRectOf,
  worldPointToCellFloat,
  WORLD_SCALE,
  FIXED_QUALITY,
  QUALITY_PRESETS,
  type SceneState,
  type OfficeItemType,
} from './layoutBridge'

export type { OfficeItemType }
export type DraggableItemType = 'desk' | 'wall' | 'door' | 'decor'
import { buildOfficeScene, updatePresenceColors, updateAvatarAnimations, clearAvatarAnimation, type CharacterTemplate } from './three/scene'
import type { OfficeLayoutData, PresenceItem } from '../../api/office'
import { t } from '../../i18n'

interface Office3DViewProps {
  layout: OfficeLayoutData
  presenceMap: Map<string, PresenceItem>
  onSelectEmployee: (employeeId: string) => void
  selectedEmployeeId?: string | null
  onFallbackTo2D?: () => void
  /** Camera panel preset: isometric 45° or straight top-down. */
  cameraPreset?: 'iso' | 'top'
  /** Bump to re-apply the preset (e.g. after orbiting away). */
  cameraNonce?: number
  /** Build palette selection: footprint in grid cells while placing. */
  placementSize?: { w: number; h: number } | null
  /** Click/tap on the 3D floor places the selected item at this cell. */
  onPlaceAtCell?: (cell: { x: number; y: number }) => void
  /** Currently selected layout item (shared with 2D); outlined in 3D. */
  selectedItem?: { type: OfficeItemType; id: string } | null
  /** Clicking an item in 3D selects it in the shared layout state. */
  onSelectItem?: (item: { type: OfficeItemType; id: string } | null) => void
  /** Dragging a desk/decor/wall/door in 3D moves it in the shared
   *  layout (fractional cells, same semantics as the 2D drag). */
  onItemDragStart?: (type: DraggableItemType, id: string, cell: { x: number; y: number }) => void
  onItemDragMove?: (cell: { x: number; y: number }) => void
  onItemDragEnd?: () => void
  /** Assign mode: clicks assign instead of selecting/dragging. */
  assignMode?: boolean
}

/** World point on the office floor -> layout grid cell (origin bound). */
export function floorPointToCell(point: { x: number; z: number }): { x: number; y: number } {
  const cell = worldPointToCellFloat(point)
  return { x: Math.max(0, Math.floor(cell.x)), y: Math.max(0, Math.floor(cell.y)) }
}

/**
 * Interactive 3D office. Shares the exact layout document + presence state
 * with the 2D view. Renderer is created ONCE; layout changes rebuild only
 * the office group, presence changes recolor in place. Graphics are
 * fixed at the highest preset automatically (no quality selector, no
 * FPS cap, no auto-degrade); the FPS meter shows the true frame rate.
 */
export default function Office3DView({ layout, presenceMap, onSelectEmployee, selectedEmployeeId, onFallbackTo2D, cameraPreset = 'iso', cameraNonce = 0, placementSize = null, onPlaceAtCell, selectedItem = null, onSelectItem, onItemDragStart, onItemDragMove, onItemDragEnd, assignMode = false }: Office3DViewProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [fps, setFps] = useState(0)
  const [fallback, setFallback] = useState<string | null>(null)
  const [retryNonce, setRetryNonce] = useState(0)
  // GLB employee character; null = still loading or failed -> procedural
  // fallback avatars are shown instead (never a broken/empty office).
  const [characterTemplate, setCharacterTemplate] = useState<CharacterTemplate | null>(null)
  // Follow the app theme: dark mode gets a night office, not daylight.
  const [dark, setDark] = useState(() =>
    typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark')
  useEffect(() => {
    const el = document.documentElement
    const update = () => setDark(el.dataset.theme === 'dark')
    update()
    const observer = new MutationObserver(update)
    observer.observe(el, { attributes: true, attributeFilter: ['data-theme'] })
    return () => observer.disconnect()
  }, [])
  const darkRef = useRef(dark)
  darkRef.current = dark

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js')
        const gltf = await new GLTFLoader().loadAsync(`${import.meta.env.BASE_URL}models/employee.glb`)
        if (!cancelled) setCharacterTemplate({ scene: gltf.scene, animations: gltf.animations })
      } catch (e) {
        console.warn('Employee 3D model failed to load; using procedural avatars', e)
      }
    })()
    return () => { cancelled = true }
  }, [])

  const cameraPresetRef = useRef(cameraPreset)
  cameraPresetRef.current = cameraPreset
  const selectedRef = useRef(selectedEmployeeId ?? null)
  selectedRef.current = selectedEmployeeId ?? null
  const onSelectRef = useRef(onSelectEmployee)
  onSelectRef.current = onSelectEmployee
  const presenceRef = useRef(presenceMap)
  presenceRef.current = presenceMap
  const placementRef = useRef({ placementSize, onPlaceAtCell })
  placementRef.current = { placementSize, onPlaceAtCell }
  const editRef = useRef({ onSelectItem, onItemDragStart, onItemDragMove, onItemDragEnd, assignMode })
  editRef.current = { onSelectItem, onItemDragStart, onItemDragMove, onItemDragEnd, assignMode }

  const layoutKey = useMemo(() => JSON.stringify(layout) + (dark ? '|dark' : '|light'), [layout, dark])
  const layoutRef = useRef(layout)
  layoutRef.current = layout

  // Mutable three.js handles, created once per mount/retry.
  const ctxRef = useRef<{
    renderer: THREE.WebGLRenderer
    scene: THREE.Scene
    camera: THREE.PerspectiveCamera
    controls: OrbitControls
    group: THREE.Group | null
    disposeGroup: (() => void) | null
    avatarMeshes: Map<string, THREE.Object3D>
    labelSprites: Map<string, THREE.Sprite>
    state: SceneState | null
    builtLayoutKey: string
    ghost: THREE.Mesh | null
    selectionLine: THREE.LineLoop | null
    userOrbited: boolean
    bounds: { width: number; depth: number; centerX: number; centerZ: number }
  } | null>(null)

  // Create renderer/scene/camera/controls exactly once (per retry).
  useEffect(() => {
    const container = containerRef.current
    if (!container || fallback) return
    let renderer: THREE.WebGLRenderer
    try {
      renderer = new THREE.WebGLRenderer({ antialias: QUALITY_PRESETS[FIXED_QUALITY].antialias, powerPreference: 'high-performance' })
    } catch (e) {
      setFallback(e instanceof Error ? e.message : t("WebGL غير متاح"))
      return
    }
    const width = Math.max(container.clientWidth, 280)
    const height = Math.max(container.clientHeight, 280)
    renderer.setSize(width, height)
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, QUALITY_PRESETS[FIXED_QUALITY].pixelRatioCap))
    renderer.shadowMap.enabled = QUALITY_PRESETS[FIXED_QUALITY].shadows
    renderer.domElement.setAttribute('aria-label', t("عرض المكتب ثلاثي الأبعاد"))
    container.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    // Backdrop follows the app theme (daylight sky / night office).
    const isDark = darkRef.current
    scene.background = new THREE.Color(isDark ? 0x211a13 : 0xf7f4ee)
    const bounds = layoutBounds(layoutRef.current)
    const span = Math.max(bounds.width, bounds.depth)
    scene.fog = new THREE.Fog(isDark ? 0x211a13 : 0xf7f4ee, span * 2.6, span * 5.5)
    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 300)
    // Fit the whole office in frame for the container's aspect ratio
    // (a fixed offset cropped the sides/labels on narrow containers).
    const frame = cameraFrameForBounds(bounds, camera.aspect, cameraPresetRef.current)
    camera.position.set(frame.position.x, frame.position.y, frame.position.z)
    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(frame.target.x, frame.target.y, frame.target.z)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.maxPolarAngle = Math.PI / 2 - 0.05
    controls.minDistance = 2.2
    controls.maxDistance = frame.maxDistance
    controls.update()
    controls.addEventListener('start', () => {
      if (ctxRef.current) ctxRef.current.userOrbited = true
    })

    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = isDark ? 1.0 : 1.18
    renderer.outputColorSpace = THREE.SRGBColorSpace
    const hemi = new THREE.HemisphereLight(
      isDark ? 0x8fb4dd : 0xffffff, isDark ? 0x1c2a3f : 0xe8d9bd, isDark ? 0.85 : 1.25)
    hemi.name = 'office-hemi'
    scene.add(hemi)
    const ambient = new THREE.AmbientLight(isDark ? 0xbfd4ee : 0xfff6e5, isDark ? 0.3 : 0.35)
    ambient.name = 'office-ambient'
    scene.add(ambient)
    // Sun streaming through the back/left window walls.
    const dir = new THREE.DirectionalLight(isDark ? 0xffd9a0 : 0xfff1d6, isDark ? 1.5 : 2.1)
    dir.name = 'office-sun'
    dir.position.set(bounds.centerX - span * 0.7, span * 1.25, bounds.centerZ - span * 0.9)
    dir.castShadow = QUALITY_PRESETS[FIXED_QUALITY].shadows
    dir.shadow.mapSize.set(2048, 2048)
    dir.shadow.camera.left = -span; dir.shadow.camera.right = span
    dir.shadow.camera.top = span; dir.shadow.camera.bottom = -span
    dir.shadow.bias = -0.0004
    scene.add(dir)
    const fill = new THREE.DirectionalLight(isDark ? 0x6f9fd8 : 0xbfe3ff, isDark ? 0.4 : 0.55)
    fill.name = 'office-fill'
    fill.position.set(bounds.centerX - span, span * 0.7, bounds.centerZ + span)
    scene.add(fill)

    ctxRef.current = {
      renderer, scene, camera, controls,
      group: null, disposeGroup: null,
      avatarMeshes: new Map(), labelSprites: new Map(),
      state: null, builtLayoutKey: '', ghost: null,
      selectionLine: null, userOrbited: false, bounds,
    }

    // Pointer editing mirrors 2D on the SAME layout document: click an
    // item to select it, drag desks/decor/walls/doors to move them,
    // click an employee for their detail panel, click the floor while
    // placing to add the build-palette item.
    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()
    const floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)
    const floorHit = new THREE.Vector3()
    const setPointer = (ev: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect()
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1
      raycaster.setFromCamera(pointer, camera)
    }
    const cellFloatAtPointer = (ev: PointerEvent) => {
      setPointer(ev)
      return raycaster.ray.intersectPlane(floorPlane, floorHit)
        ? worldPointToCellFloat(floorHit)
        : null
    }
    const cellAtPointer = (ev: PointerEvent) => {
      const cell = cellFloatAtPointer(ev)
      return cell ? { x: Math.max(0, Math.floor(cell.x)), y: Math.max(0, Math.floor(cell.y)) } : null
    }
    type Pick =
      | { kind: 'employee'; employeeId: string; deskId: string }
      | { kind: 'item'; type: OfficeItemType; id: string }
    const pickAtPointer = (ev: PointerEvent): Pick | null => {
      const ctx = ctxRef.current
      if (!ctx?.group) return null
      setPointer(ev)
      const hits = raycaster.intersectObjects(ctx.group.children, true)
      for (const hit of hits) {
        let obj: THREE.Object3D | null = hit.object
        while (obj) {
          if (obj.userData.officeItem) {
            const item = obj.userData.officeItem as { type: OfficeItemType; id: string }
            return { kind: 'item', type: item.type, id: item.id }
          }
          if (obj.userData.deskId && obj.userData.employeeId) {
            return {
              kind: 'employee',
              employeeId: obj.userData.employeeId as string,
              deskId: obj.userData.deskId as string,
            }
          }
          obj = obj.parent
        }
      }
      return null
    }
    const draggableOf = (pick: Pick | null): { type: DraggableItemType; id: string } | null => {
      if (!pick) return null
      if (pick.kind === 'employee') return { type: 'desk', id: pick.deskId }
      return pick.type === 'desk' || pick.type === 'decor' || pick.type === 'wall' || pick.type === 'door'
        ? { type: pick.type, id: pick.id }
        : null
    }
    // Translucent footprint ghost that follows the pointer while placing.
    const ghost = new THREE.Mesh(
      new THREE.BoxGeometry(1, 0.5, 1),
      new THREE.MeshBasicMaterial({
        color: 0xe8930c, transparent: true, opacity: 0.35, depthWrite: false,
      }),
    )
    ghost.name = 'placement-ghost'
    ghost.visible = false
    scene.add(ghost)
    if (ctxRef.current) ctxRef.current.ghost = ghost
    let downAt = { x: 0, y: 0 }
    let downCell: { x: number; y: number } | null = null
    let dragTarget: { type: DraggableItemType; id: string } | null = null
    let draggingItem = false
    const onMove = (ev: PointerEvent) => {
      const size = placementRef.current.placementSize
      if (size) {
        const cell = cellAtPointer(ev)
        if (!cell) { ghost.visible = false; return }
        ghost.scale.set(size.w * WORLD_SCALE, 1, size.h * WORLD_SCALE)
        ghost.position.set(
          (cell.x + size.w / 2) * WORLD_SCALE, 0.25, (cell.y + size.h / 2) * WORLD_SCALE)
        ghost.visible = true
        return
      }
      ghost.visible = false
      if (!dragTarget || !downCell) return
      if (!draggingItem && Math.hypot(ev.clientX - downAt.x, ev.clientY - downAt.y) <= 6) return
      const cell = cellFloatAtPointer(ev)
      if (!cell) return
      if (!draggingItem) {
        draggingItem = true
        editRef.current.onItemDragStart?.(dragTarget.type, dragTarget.id, downCell)
      }
      editRef.current.onItemDragMove?.(cell)
    }
    const onDown = (ev: PointerEvent) => {
      downAt = { x: ev.clientX, y: ev.clientY }
      downCell = cellFloatAtPointer(ev)
      draggingItem = false
      dragTarget = null
      if (placementRef.current.placementSize || editRef.current.assignMode) return
      dragTarget = draggableOf(pickAtPointer(ev))
      // Starting on a movable item drags it instead of orbiting.
      if (dragTarget) {
        controls.enabled = false
        try { renderer.domElement.setPointerCapture(ev.pointerId) } catch { /* noop */ }
      }
    }
    const onUp = (ev: PointerEvent) => {
      controls.enabled = true
      try { renderer.domElement.releasePointerCapture(ev.pointerId) } catch { /* noop */ }
      const wasDragging = draggingItem
      draggingItem = false
      dragTarget = null
      if (wasDragging) {
        editRef.current.onItemDragEnd?.()
        return
      }
      if (Math.hypot(ev.clientX - downAt.x, ev.clientY - downAt.y) > 6) return
      const placing = placementRef.current
      if (placing.placementSize && placing.onPlaceAtCell) {
        const cell = cellAtPointer(ev)
        if (cell) placing.onPlaceAtCell(cell)
        return
      }
      const pick = pickAtPointer(ev)
      if (pick?.kind === 'employee') {
        onSelectRef.current(pick.employeeId)
        const ctx = ctxRef.current
        const avatarObj = ctx?.avatarMeshes.get(pick.employeeId)
        if (avatarObj && !editRef.current.assignMode) {
          const p = new THREE.Vector3()
          avatarObj.getWorldPosition(p)
          controls.target.set(p.x, 0.8, p.z)
          if (ctx) ctx.userOrbited = true
        }
      } else if (pick?.kind === 'item') {
        editRef.current.onSelectItem?.({ type: pick.type, id: pick.id })
      } else {
        editRef.current.onSelectItem?.(null)
      }
    }
    renderer.domElement.addEventListener('pointerdown', onDown)
    renderer.domElement.addEventListener('pointerup', onUp)
    renderer.domElement.addEventListener('pointercancel', onUp)
    renderer.domElement.addEventListener('pointermove', onMove)

    const onResize = () => {
      const w = Math.max(container.clientWidth, 280)
      const h = Math.max(container.clientHeight, 280)
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
    }
    window.addEventListener('resize', onResize)
    const resizeObserver = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(onResize)
      : null
    resizeObserver?.observe(container)

    let raf = 0
    let running = false
    let onScreen = true
    let frames = 0
    let lastFpsAt = performance.now()
    let lastLabelAt = 0
    let lastTime = performance.now()
    const animate = () => {
      raf = requestAnimationFrame(animate)
      const now = performance.now()
      const deltaTime = Math.min((now - lastTime) / 1000, 0.1) // clamp after pauses
      lastTime = now
      frames++
      if (now - lastFpsAt >= 1000) {
        const current = Math.round((frames * 1000) / (now - lastFpsAt))
        setFps(current)
        frames = 0
        lastFpsAt = now
      }
      if (now - lastLabelAt >= 250) {
        lastLabelAt = now
        const ctx = ctxRef.current
        if (ctx?.state) {
          const shown = labelsToShow(
            ctx.state.avatars.map((a) => ({ id: a.employeeId, x: a.x, z: a.z })),
            { x: camera.position.x, z: camera.position.z },
            FIXED_QUALITY,
            selectedRef.current,
            1.15,
          )
          const shownSet = new Set(shown)
          ctx.labelSprites.forEach((sprite, id) => { sprite.visible = shownSet.has(id) })
        }
      }
      // Update avatar procedural animations
      const ctx = ctxRef.current
      if (ctx?.state) {
        updateAvatarAnimations(deltaTime, ctx.state)
      }
      controls.update()
      renderer.render(scene, camera)
    }
    // Fully pause (no rAF at all) while the tab is hidden or the office
    // is scrolled out of view; resume with fresh timers so the FPS
    // meter doesn't read the pause as a stall.
    const syncLoop = () => {
      const shouldRun = !document.hidden && onScreen
      if (shouldRun && !running) {
        running = true
        lastTime = lastFpsAt = performance.now()
        frames = 0
        raf = requestAnimationFrame(animate)
      } else if (!shouldRun && running) {
        running = false
        cancelAnimationFrame(raf)
      }
    }
    const onVisibility = () => syncLoop()
    document.addEventListener('visibilitychange', onVisibility)
    const observer = typeof IntersectionObserver !== 'undefined'
      ? new IntersectionObserver((entries) => { onScreen = entries[0]?.isIntersecting ?? true; syncLoop() })
      : null
    observer?.observe(container)
    syncLoop()

    return () => {
      running = false
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVisibility)
      observer?.disconnect()
      window.removeEventListener('resize', onResize)
      resizeObserver?.disconnect()
      renderer.domElement.removeEventListener('pointerdown', onDown)
      renderer.domElement.removeEventListener('pointerup', onUp)
      renderer.domElement.removeEventListener('pointercancel', onUp)
      renderer.domElement.removeEventListener('pointermove', onMove)
      ghost.geometry.dispose()
      ;(ghost.material as THREE.Material).dispose()
      if (ctxRef.current?.selectionLine) {
        ctxRef.current.selectionLine.geometry.dispose()
        ;(ctxRef.current.selectionLine.material as THREE.Material).dispose()
      }
      controls.dispose()
      ctxRef.current?.disposeGroup?.()
      // Clear all avatar animations
      if (ctxRef.current?.state) {
        ctxRef.current.state.avatars.forEach((a) => clearAvatarAnimation(a.employeeId))
      }
      renderer.dispose()
      renderer.forceContextLoss()
      renderer.domElement.remove()
      ctxRef.current = null
    }
    // deps intentionally limited: renderer created once
  }, [retryNonce, fallback])

  useEffect(() => {
    if (!placementSize && ctxRef.current?.ghost) ctxRef.current.ghost.visible = false
  }, [placementSize])

  // Rebuild office group only when the layout document itself changes.
  useEffect(() => {
    const ctx = ctxRef.current
    const buildKey = layoutKey + (characterTemplate ? '|glb' : '|procedural')
    if (!ctx || ctx.builtLayoutKey === buildKey) return
    const state = buildSceneState(layoutRef.current, presenceRef.current, darkRef.current)
    ctx.disposeGroup?.()
    if (ctx.group) ctx.scene.remove(ctx.group)
    const built = buildOfficeScene(state, FIXED_QUALITY, characterTemplate)
    ctx.scene.add(built.group)
    ctx.group = built.group
    ctx.disposeGroup = built.dispose
    ctx.avatarMeshes = built.avatarMeshes
    ctx.labelSprites = built.labelSprites
    ctx.state = state
    ctx.builtLayoutKey = buildKey
  }, [layoutKey, retryNonce, characterTemplate])

  // Theme switch while mounted: retint backdrop + lights in place
  // (the office group rebuilds via layoutKey with the dark palette).
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx) return
    const bounds = layoutBounds(layoutRef.current)
    const span = Math.max(bounds.width, bounds.depth)
    ctx.scene.background = new THREE.Color(dark ? 0x211a13 : 0xf7f4ee)
    ctx.scene.fog = new THREE.Fog(dark ? 0x211a13 : 0xf7f4ee, span * 2.6, span * 5.5)
    ctx.renderer.toneMappingExposure = dark ? 1.0 : 1.18
    const hemi = ctx.scene.getObjectByName('office-hemi') as THREE.HemisphereLight | undefined
    if (hemi) { hemi.color.set(dark ? 0x8fb4dd : 0xffffff); hemi.groundColor.set(dark ? 0x1c2a3f : 0xe8d9bd); hemi.intensity = dark ? 0.85 : 1.25 }
    const sun = ctx.scene.getObjectByName('office-sun') as THREE.DirectionalLight | undefined
    if (sun) { sun.color.set(dark ? 0xffd9a0 : 0xfff1d6); sun.intensity = dark ? 1.5 : 2.1 }
  }, [dark])

  // Camera panel preset: glide the orbit camera to iso / top framing
  // (same framing as mount and post-resize, so presets never jump).
  useEffect(() => {
    if (!cameraNonce) return
    const ctx = ctxRef.current
    if (!ctx) return
    const bounds = layoutBounds(layoutRef.current)
    const frame = cameraFrameForBounds(bounds, ctx.camera.aspect, cameraPreset)
    ctx.camera.position.set(frame.position.x, frame.position.y, frame.position.z)
    ctx.controls.target.set(frame.target.x, frame.target.y, frame.target.z)
    ctx.controls.maxDistance = frame.maxDistance
    ctx.userOrbited = false
    ctx.bounds = bounds
    ctx.controls.update()
  }, [cameraNonce, cameraPreset])

  // Office resized (in either view) while 3D is mounted: reframe so the
  // new floor fits, and move fog/shadow/light bounds with it. If the
  // user has orbited/focused, shift camera+target by the centre delta
  // instead of resetting their viewpoint.
  const boundsKey = useMemo(() => {
    const b = layoutBounds(layout)
    return `${b.width}x${b.depth}`
  }, [layout])
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx) return
    const bounds = layoutBounds(layoutRef.current)
    const prev = ctx.bounds
    if (prev.width === bounds.width && prev.depth === bounds.depth) return
    const span = Math.max(bounds.width, bounds.depth)
    ctx.scene.fog = new THREE.Fog(
      darkRef.current ? 0x211a13 : 0xf7f4ee, span * 2.6, span * 5.5)
    const sun = ctx.scene.getObjectByName('office-sun') as THREE.DirectionalLight | undefined
    if (sun) {
      sun.position.set(bounds.centerX - span * 0.7, span * 1.25, bounds.centerZ - span * 0.9)
      sun.shadow.camera.left = -span; sun.shadow.camera.right = span
      sun.shadow.camera.top = span; sun.shadow.camera.bottom = -span
      sun.shadow.camera.updateProjectionMatrix()
    }
    const fill = ctx.scene.getObjectByName('office-fill') as THREE.DirectionalLight | undefined
    if (fill) fill.position.set(bounds.centerX - span, span * 0.7, bounds.centerZ + span)
    const frame = cameraFrameForBounds(bounds, ctx.camera.aspect, cameraPresetRef.current)
    ctx.controls.maxDistance = frame.maxDistance
    if (ctx.userOrbited) {
      const dx = bounds.centerX - prev.centerX
      const dz = bounds.centerZ - prev.centerZ
      ctx.camera.position.x += dx
      ctx.camera.position.z += dz
      ctx.controls.target.x += dx
      ctx.controls.target.z += dz
    } else {
      ctx.camera.position.set(frame.position.x, frame.position.y, frame.position.z)
      ctx.controls.target.set(frame.target.x, frame.target.y, frame.target.z)
    }
    ctx.bounds = bounds
    ctx.controls.update()
  }, [boundsKey, retryNonce])

  // Selection outline: same selected item as 2D, outlined on the floor.
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx) return
    if (ctx.selectionLine) {
      ctx.scene.remove(ctx.selectionLine)
      ctx.selectionLine.geometry.dispose()
      ;(ctx.selectionLine.material as THREE.Material).dispose()
      ctx.selectionLine = null
    }
    if (!selectedItem) return
    const rect = itemRectOf(layoutRef.current, selectedItem.type, selectedItem.id)
    if (!rect) return
    const y = 0.08
    const points = [
      new THREE.Vector3(rect.x * WORLD_SCALE, y, rect.y * WORLD_SCALE),
      new THREE.Vector3((rect.x + rect.w) * WORLD_SCALE, y, rect.y * WORLD_SCALE),
      new THREE.Vector3((rect.x + rect.w) * WORLD_SCALE, y, (rect.y + rect.h) * WORLD_SCALE),
      new THREE.Vector3(rect.x * WORLD_SCALE, y, (rect.y + rect.h) * WORLD_SCALE),
    ]
    const line = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({ color: 0xe8930c }),
    )
    line.name = 'selection-outline'
    ctx.scene.add(line)
    ctx.selectionLine = line
  }, [selectedItem, layoutKey, retryNonce])

  // Presence updates recolor/relabel in place — never rebuild.
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx?.group) return
    const state = buildSceneState(layoutRef.current, presenceMap, darkRef.current)

    // Clear animations for avatars that no longer exist
    if (ctx.state) {
      const currentEmployeeIds = new Set(state.avatars.map((a) => a.employeeId))
      ctx.state.avatars.forEach((a) => {
        if (!currentEmployeeIds.has(a.employeeId)) {
          clearAvatarAnimation(a.employeeId)
        }
      })
    }

    ctx.state = state
    updatePresenceColors(ctx.group, state)
  }, [presenceMap])

  if (fallback) {
    return (
      <div className="office-3d-fallback" data-testid="office3d-fallback" role="alert">
        <span>{t("تعذر تحميل العرض ثلاثي الأبعاد")}</span>
        <p>{fallback}</p>
        <button className="btn btn-primary" onClick={() => { setFallback(null); setRetryNonce((n) => n + 1) }}>
          {t("إعادة المحاولة")}
        </button>
        {onFallbackTo2D && (
          <button className="btn btn-secondary" onClick={onFallbackTo2D}>
            {t("التبديل للعرض ثنائي الأبعاد")}
          </button>
        )}
      </div>
    )
  }

  return (
    <div ref={containerRef} className="office-3d-container" data-testid="office-3d-view"
      style={placementSize ? { cursor: 'crosshair', touchAction: 'none' } : undefined}>
      <div className="office-3d-overlay">
        <span className="office-3d-fps">{fps} FPS</span>
      </div>
    </div>
  )
}
