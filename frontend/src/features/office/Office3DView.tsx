import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import {
  buildSceneState,
  layoutBounds,
  labelsToShow,
  WORLD_SCALE,
  FIXED_QUALITY,
  QUALITY_PRESETS,
  type SceneState,
} from './layoutBridge'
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
}

/** World point on the office floor -> layout grid cell (origin bound). */
export function floorPointToCell(point: { x: number; z: number }): { x: number; y: number } {
  return {
    x: Math.max(0, Math.floor(point.x / WORLD_SCALE)),
    y: Math.max(0, Math.floor(point.z / WORLD_SCALE)),
  }
}

/**
 * Interactive 3D office. Shares the exact layout document + presence state
 * with the 2D view. Renderer is created ONCE; layout changes rebuild only
 * the office group, presence changes recolor in place. Graphics are
 * fixed at the highest preset automatically (no quality selector, no
 * FPS cap, no auto-degrade); the FPS meter shows the true frame rate.
 */
export default function Office3DView({ layout, presenceMap, onSelectEmployee, selectedEmployeeId, onFallbackTo2D, cameraPreset = 'iso', cameraNonce = 0, placementSize = null, onPlaceAtCell }: Office3DViewProps) {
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
    const vFov = THREE.MathUtils.degToRad(camera.fov)
    const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect)
    const fitDistance = Math.max(
      (bounds.width / 2 + 0.7) / Math.tan(hFov / 2),
      (bounds.depth / 2 + 1.1) / Math.tan(vFov / 2),
    ) * 1.12
    if (cameraPresetRef.current === 'top') {
      camera.position.set(bounds.centerX, fitDistance * 1.35, bounds.centerZ + 0.01)
    } else {
      // True isometric-style framing: 45° azimuth, equal x/z offsets.
      camera.position.set(
        bounds.centerX + fitDistance * 0.62,
        fitDistance * 0.72,
        bounds.centerZ + fitDistance * 0.62,
      )
    }
    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(bounds.centerX, 0.35, bounds.centerZ)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.maxPolarAngle = Math.PI / 2 - 0.05
    controls.minDistance = 2.2
    controls.maxDistance = span * 3
    controls.update()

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
    }

    // Click (not drag): place the build-palette item on the floor while
    // placing, otherwise select the clicked avatar + focus the camera.
    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()
    const floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)
    const floorHit = new THREE.Vector3()
    const cellAtPointer = (ev: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect()
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1
      raycaster.setFromCamera(pointer, camera)
      return raycaster.ray.intersectPlane(floorPlane, floorHit)
        ? floorPointToCell(floorHit)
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
    const onMove = (ev: PointerEvent) => {
      const size = placementRef.current.placementSize
      if (!size) { ghost.visible = false; return }
      const cell = cellAtPointer(ev)
      if (!cell) { ghost.visible = false; return }
      ghost.scale.set(size.w * WORLD_SCALE, 1, size.h * WORLD_SCALE)
      ghost.position.set(
        (cell.x + size.w / 2) * WORLD_SCALE, 0.25, (cell.y + size.h / 2) * WORLD_SCALE)
      ghost.visible = true
    }
    let downAt = { x: 0, y: 0 }
    const onDown = (ev: PointerEvent) => { downAt = { x: ev.clientX, y: ev.clientY } }
    const onUp = (ev: PointerEvent) => {
      if (Math.hypot(ev.clientX - downAt.x, ev.clientY - downAt.y) > 6) return
      const ctx = ctxRef.current
      if (!ctx) return
      const placing = placementRef.current
      if (placing.placementSize && placing.onPlaceAtCell) {
        const cell = cellAtPointer(ev)
        if (cell) placing.onPlaceAtCell(cell)
        return
      }
      const rect = renderer.domElement.getBoundingClientRect()
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1
      raycaster.setFromCamera(pointer, camera)
      const hits = raycaster.intersectObjects(Array.from(ctx.avatarMeshes.values()), true)
      let obj: THREE.Object3D | null = hits[0]?.object ?? null
      while (obj && !obj.userData.employeeId) obj = obj.parent
      if (obj?.userData.employeeId) {
        onSelectRef.current(obj.userData.employeeId as string)
        const p = new THREE.Vector3()
        obj.getWorldPosition(p)
        controls.target.set(p.x, 0.8, p.z)
      }
    }
    renderer.domElement.addEventListener('pointerdown', onDown)
    renderer.domElement.addEventListener('pointerup', onUp)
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
      renderer.domElement.removeEventListener('pointermove', onMove)
      ghost.geometry.dispose()
      ;(ghost.material as THREE.Material).dispose()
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

  // Camera panel preset: glide the orbit camera to iso / top framing.
  useEffect(() => {
    if (!cameraNonce) return
    const ctx = ctxRef.current
    if (!ctx) return
    const bounds = layoutBounds(layoutRef.current)
    const span = Math.max(bounds.width, bounds.depth)
    const dist = span * 1.55
    if (cameraPreset === 'top') {
      ctx.camera.position.set(bounds.centerX, dist * 1.2, bounds.centerZ + 0.01)
    } else {
      ctx.camera.position.set(
        bounds.centerX + dist * 0.62, dist * 0.72, bounds.centerZ + dist * 0.62)
    }
    ctx.controls.target.set(bounds.centerX, 0.35, bounds.centerZ)
    ctx.controls.update()
  }, [cameraNonce, cameraPreset])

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
