// Viewport profile: geometry (actual width/height/orientation) plus
// device capabilities (coarse pointer / no hover), kept live across
// resize, rotation and visual-viewport changes (tablet split-screen,
// foldables, browser chrome collapsing). CSS media queries mirror
// these breakpoints so first paint is already correct; the profile
// is exposed as data-viewport for capability-specific rules/tests.
import { useEffect, useState } from 'react'

export type ViewportProfile =
  | 'phone'
  | 'tablet-portrait'
  | 'tablet-landscape'
  | 'desktop'

export interface ViewportMetrics {
  width: number
  height: number
  coarsePointer: boolean
  hoverNone: boolean
}

export function classifyViewport(m: ViewportMetrics): ViewportProfile {
  const { width, height } = m
  const portrait = height >= width
  const touchLike = m.coarsePointer || m.hoverNone
  // Phones: narrow in either orientation, plus landscape phones
  // (wide but very short, touch) which must keep the drawer shell.
  if (width <= 720 || (touchLike && height <= 500 && width <= 1000)) {
    return 'phone'
  }
  // Tablet portrait keeps a labelled sidebar (names + icons): it is
  // wide enough for ~216px of nav and still leaves a usable page.
  if (portrait && width <= 1024) return 'tablet-portrait'
  // Tablet landscape (incl. large tablets up to 1366 CSS px when the
  // device is touch-like) gets the narrower full sidebar.
  if (!portrait && (width <= 1180 || (touchLike && width <= 1366))) {
    return 'tablet-landscape'
  }
  return 'desktop'
}

export function readViewportMetrics(): ViewportMetrics {
  const vv = typeof window !== 'undefined' ? window.visualViewport : null
  const width = Math.round(vv?.width || window.innerWidth || 0)
  const height = Math.round(vv?.height || window.innerHeight || 0)
  let coarsePointer = false
  let hoverNone = false
  try {
    coarsePointer = window.matchMedia('(pointer: coarse)').matches
    hoverNone = window.matchMedia('(hover: none)').matches
  } catch {
    /* matchMedia unavailable: geometry alone still classifies */
  }
  return { width, height, coarsePointer, hoverNone }
}

export function useViewportProfile(): ViewportProfile {
  const [profile, setProfile] = useState<ViewportProfile>(() =>
    typeof window === 'undefined' ? 'desktop' : classifyViewport(readViewportMetrics()),
  )
  useEffect(() => {
    let raf = 0
    const update = () => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() =>
        setProfile(classifyViewport(readViewportMetrics())),
      )
    }
    update()
    window.addEventListener('resize', update)
    window.addEventListener('orientationchange', update)
    window.visualViewport?.addEventListener('resize', update)
    const queries = [
      '(pointer: coarse)',
      '(hover: none)',
      '(orientation: portrait)',
    ].map((q) => {
      try {
        return window.matchMedia(q)
      } catch {
        return null
      }
    })
    queries.forEach((mq) => mq?.addEventListener?.('change', update))
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', update)
      window.removeEventListener('orientationchange', update)
      window.visualViewport?.removeEventListener('resize', update)
      queries.forEach((mq) => mq?.removeEventListener?.('change', update))
    }
  }, [])
  return profile
}
