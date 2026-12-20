import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import {
  buildSceneState,
  layoutBounds,
  labelsToShow,
  nextQuality,
  QUALITY_PRESETS,
  type QualityPreset,
  type SceneState,
} from './layoutBridge'
import { buildOfficeScene, updatePresenceColors, updateAvatarAnimations, clearAvatarAnimation } from './three/scene'
import type { OfficeLayoutData, PresenceItem } from '../../api/office'
import { t } from '../../i18n'

interface Office3DViewProps {
  layout: OfficeLayoutData
  presenceMap: Map<string, PresenceItem>
  onSelectEmployee: (employeeId: string) => void
  selectedEmployeeId?: string | null
  onFallbackTo2D?: () => void
}

/**
 * Interactive 3D office. Shares the exact layout document + presence state
 * with the 2D view. Renderer is created ONCE; layout changes rebuild only
 * the office group, presence changes recolor in place. Low-poly, capped
 * pixel ratio, quality presets + auto-degrade for modest hardware.
 */
export default function Office3DView({ layout, presenceMap, onSelectEmployee, selectedEmployeeId, onFallbackTo2D }: Office3DViewProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [quality, setQuality] = useState<QualityPreset>('low')
  const [fps, setFps] = useState(0)
  const [fallback, setFallback] = useState<string | null>(null)
  const [retryNonce, setRetryNonce] = useState(0)

  const qualityRef = useRef(quality)
  qualityRef.current = quality
  const selectedRef = useRef(selectedEmployeeId ?? null)
  selectedRef.current = selectedEmployeeId ?? null
  const onSelectRef = useRef(onSelectEmployee)
  onSelectRef.current = onSelectEmployee
  const presenceRef = useRef(presenceMap)
  presenceRef.current = presenceMap

  const layoutKey = useMemo(() => JSON.stringify(layout), [layout])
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
  } | null>(null)

  // Create renderer/scene/camera/controls exactly once (per retry).
  useEffect(() => {
    const container = containerRef.current
    if (!container || fallback) return
    let renderer: THREE.WebGLRenderer
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'low-power' })
    } catch (e) {
      setFallback(e instanceof Error ? e.message : t("WebGL غير متاح"))
      return
    }
    const width = Math.max(container.clientWidth, 320)
    const height = Math.max(container.clientHeight, 640)
    renderer.setSize(width, height)
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, QUALITY_PRESETS[qualityRef.current].pixelRatioCap))
    renderer.shadowMap.enabled = QUALITY_PRESETS[qualityRef.current].shadows
    renderer.domElement.setAttribute('aria-label', t("عرض المكتب ثلاثي الأبعاد"))
    container.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0xf1f5f9)
    const bounds = layoutBounds(layoutRef.current)
    const span = Math.max(bounds.width, bounds.depth)
    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 300)
    camera.position.set(bounds.centerX + span * 0.18, span * 0.42, bounds.centerZ + span * 0.46)
    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(bounds.centerX, 0, bounds.centerZ)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.maxPolarAngle = Math.PI / 2 - 0.05
    controls.minDistance = 6
    controls.maxDistance = span * 3
    controls.update()

    scene.add(new THREE.AmbientLight(0xffffff, 0.85))
    const dir = new THREE.DirectionalLight(0xffffff, 1.1)
    dir.position.set(bounds.centerX + span, span * 1.4, bounds.centerZ + span * 0.5)
    dir.castShadow = QUALITY_PRESETS[qualityRef.current].shadows
    scene.add(dir)

    ctxRef.current = {
      renderer, scene, camera, controls,
      group: null, disposeGroup: null,
      avatarMeshes: new Map(), labelSprites: new Map(),
      state: null, builtLayoutKey: '',
    }

    // Click (not drag) an avatar -> select employee + focus camera target.
    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()
    let downAt = { x: 0, y: 0 }
    const onDown = (ev: PointerEvent) => { downAt = { x: ev.clientX, y: ev.clientY } }
    const onUp = (ev: PointerEvent) => {
      if (Math.hypot(ev.clientX - downAt.x, ev.clientY - downAt.y) > 5) return
      const ctx = ctxRef.current
      if (!ctx) return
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

    const onResize = () => {
      const w = Math.max(container.clientWidth, 320)
      const h = Math.max(container.clientHeight, 420)
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
    }
    window.addEventListener('resize', onResize)

    let raf = 0
    let frames = 0
    let lastFpsAt = performance.now()
    let lowSince: number | null = null
    let lastLabelAt = 0
    let lastTime = performance.now()
    const animate = () => {
      raf = requestAnimationFrame(animate)
      if (document.hidden) return
      const now = performance.now()
      const deltaTime = (now - lastTime) / 1000 // seconds
      lastTime = now
      frames++
      if (now - lastFpsAt >= 1000) {
        const current = Math.round((frames * 1000) / (now - lastFpsAt))
        setFps(current)
        frames = 0
        lastFpsAt = now
        if (current < 24 && qualityRef.current !== 'low') {
          if (lowSince === null) lowSince = now
          else if (now - lowSince >= 3000) {
            setQuality((q) => nextQuality(q, current))
            lowSince = null
          }
        } else lowSince = null
      }
      if (now - lastLabelAt >= 250) {
        lastLabelAt = now
        const ctx = ctxRef.current
        if (ctx?.state) {
          const shown = labelsToShow(
            ctx.state.avatars.map((a) => ({ id: a.employeeId, x: a.x, z: a.z })),
            { x: camera.position.x, z: camera.position.z },
            qualityRef.current,
            selectedRef.current,
            3.5,
          )
          ctx.labelSprites.forEach((sprite, id) => { sprite.visible = shown.includes(id) })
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
    animate()

    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', onResize)
      renderer.domElement.removeEventListener('pointerdown', onDown)
      renderer.domElement.removeEventListener('pointerup', onUp)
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

  // Rebuild office group only when the layout document itself changes.
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx || ctx.builtLayoutKey === layoutKey) return
    const state = buildSceneState(layoutRef.current, presenceRef.current)
    ctx.disposeGroup?.()
    if (ctx.group) ctx.scene.remove(ctx.group)
    const built = buildOfficeScene(state, qualityRef.current)
    ctx.scene.add(built.group)
    ctx.group = built.group
    ctx.disposeGroup = built.dispose
    ctx.avatarMeshes = built.avatarMeshes
    ctx.labelSprites = built.labelSprites
    ctx.state = state
    ctx.builtLayoutKey = layoutKey
  }, [layoutKey, retryNonce])

  // Presence updates recolor/relabel in place — never rebuild.
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx?.group) return
    const state = buildSceneState(layoutRef.current, presenceMap)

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

  // Quality: pixel ratio + shadows only, no renderer recreation.
  useEffect(() => {
    const ctx = ctxRef.current
    if (!ctx) return
    const preset = QUALITY_PRESETS[quality]
    ctx.renderer.setPixelRatio(Math.min(window.devicePixelRatio, preset.pixelRatioCap))
    ctx.renderer.shadowMap.enabled = preset.shadows
    ctx.scene.traverse((o) => { if (o instanceof THREE.DirectionalLight) o.castShadow = preset.shadows })
  }, [quality])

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
    <div ref={containerRef} className="office-3d-container" data-testid="office-3d-view">
      <div className="office-3d-overlay">
        <label className="office-3d-quality">
          {t("الجودة:")}
          <select value={quality} onChange={(e) => setQuality(e.target.value as QualityPreset)} aria-label={t("مستوى الجودة")}>
            <option value="low">{t("منخفضة")}</option>
            <option value="medium">{t("متوسطة")}</option>
            <option value="high">{t("عالية")}</option>
          </select>
        </label>
        <span className="office-3d-fps">{fps} FPS</span>
      </div>
    </div>
  )
}
