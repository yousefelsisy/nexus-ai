import { useState, useRef, useEffect, useLayoutEffect, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { LANGUAGES, getLocale, setLocale, t } from './index'

interface MenuPosition {
  left: number
  width: number
  maxHeight: number
  top?: number
  bottom?: number
  placement: 'down' | 'up'
}

const MENU_WIDTH = 320
const MENU_MAX_HEIGHT = 420
const VIEWPORT_MARGIN = 12
const MENU_GAP = 8
const CLOSE_ANIMATION_MS = 160

export interface MenuAnchorRect { left: number; right: number; top: number; bottom: number }

/**
 * Anchored popover geometry: directly under the button, inline-start
 * edges aligned (left in LTR, right in RTL), clamped to the viewport.
 * Flips above only when below cannot fit a usable menu AND above has
 * more room — never merely because the full 420px would not fit.
 */
export function computeMenuPosition(
  rect: MenuAnchorRect,
  viewportWidth: number,
  viewportHeight: number,
  isRtl: boolean,
): MenuPosition {
  const width = Math.min(MENU_WIDTH, Math.max(200, viewportWidth - VIEWPORT_MARGIN * 2))
  const preferredLeft = isRtl ? rect.right - width : rect.left
  const left = Math.min(
    Math.max(preferredLeft, VIEWPORT_MARGIN),
    Math.max(VIEWPORT_MARGIN, viewportWidth - width - VIEWPORT_MARGIN),
  )
  const spaceBelow = viewportHeight - rect.bottom - MENU_GAP - VIEWPORT_MARGIN
  const spaceAbove = rect.top - MENU_GAP - VIEWPORT_MARGIN
  const usableBelow = Math.min(MENU_MAX_HEIGHT, spaceBelow)
  if (spaceBelow >= 220 || spaceBelow >= spaceAbove) {
    return {
      left, width,
      top: rect.bottom + MENU_GAP,
      maxHeight: Math.max(160, usableBelow),
      placement: 'down',
    }
  }
  return {
    left, width,
    bottom: viewportHeight - rect.top + MENU_GAP,
    maxHeight: Math.max(160, Math.min(MENU_MAX_HEIGHT, spaceAbove)),
    placement: 'up',
  }
}

function prefersReducedMotion(): boolean {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}

export function LanguageSwitcher({ collapsed = false }: { collapsed?: boolean }) {
  const [open, setOpen] = useState(false)
  const [closing, setClosing] = useState(false)
  const [search, setSearch] = useState('')
  const [position, setPosition] = useState<MenuPosition | null>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const searchRef = useRef<HTMLInputElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const closeTimerRef = useRef<number | null>(null)

  const current = getLocale()

  const needle = search.trim().toLowerCase()
  const filteredLanguages = LANGUAGES.filter(l =>
    !needle ||
    l.nativeName.toLowerCase().includes(needle) ||
    l.name.toLowerCase().includes(needle) ||
    l.code.toLowerCase().includes(needle)
  )

  const close = useCallback(() => {
    if (closeTimerRef.current !== null) return
    if (prefersReducedMotion()) {
      setOpen(false)
      setClosing(false)
      setSearch('')
      return
    }
    setClosing(true)
    closeTimerRef.current = window.setTimeout(() => {
      closeTimerRef.current = null
      setOpen(false)
      setClosing(false)
      setSearch('')
    }, CLOSE_ANIMATION_MS)
  }, [])

  const toggle = () => {
    if (open && !closing) {
      close()
    } else if (!open) {
      setOpen(true)
    }
  }

  const handleSelect = (code: string) => {
    setLocale(code)
    close()
  }

  // Anchor the menu to its button. It renders in a portal on
  // document.body with fixed positioning: inside the shell it sat
  // under transformed ancestors (.page-transition Elastic Rise,
  // auth-switch), which become the containing block for fixed
  // elements and double-offset the menu away from its button
  // (Settings/tablet), and overflow ancestors could clip it.
  const updatePosition = useCallback(() => {
    const button = buttonRef.current
    if (!button) return
    const rect = button.getBoundingClientRect()
    // visualViewport tracks the actually-visible area on tablets
    // (split-screen, on-screen keyboard, collapsing browser chrome).
    const vv = window.visualViewport
    const viewportWidth = vv?.width || window.innerWidth
    const viewportHeight = vv?.height || window.innerHeight
    const isRtl = document.documentElement.dir === 'rtl'
    setPosition(computeMenuPosition(rect, viewportWidth, viewportHeight, isRtl))
  }, [])

  useLayoutEffect(() => {
    if (!open) return
    updatePosition()
    window.addEventListener('resize', updatePosition)
    window.addEventListener('orientationchange', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    window.visualViewport?.addEventListener('resize', updatePosition)
    window.visualViewport?.addEventListener('scroll', updatePosition)
    return () => {
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('orientationchange', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
      window.visualViewport?.removeEventListener('resize', updatePosition)
      window.visualViewport?.removeEventListener('scroll', updatePosition)
    }
  }, [open, updatePosition])

  useEffect(() => {
    if (!open) return
    const handleClickOutside = (e: MouseEvent) => {
      const target = e.target as Node
      if (
        containerRef.current && !containerRef.current.contains(target) &&
        !(menuRef.current && menuRef.current.contains(target))
      ) {
        close()
      }
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        close()
        buttonRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open, close])

  useEffect(() => () => {
    if (closeTimerRef.current !== null) window.clearTimeout(closeTimerRef.current)
  }, [])

  return (
    <div ref={containerRef} className="language-switcher-container">
      <button
        type="button"
        ref={buttonRef}
        className="language-btn"
        onClick={toggle}
        aria-expanded={open && !closing}
        aria-haspopup="listbox"
        aria-label={t('تبديل اللغة')}
      >
        <span aria-hidden="true">🌐</span>
        {!collapsed && <span>{t('اللغة')}</span>}
        {!collapsed && <span className="language-current" aria-label={`${t('اللغة الحالية')}: ${LANGUAGES.find(l => l.code === current)?.nativeName}`}>
          {LANGUAGES.find(l => l.code === current)?.nativeName}
        </span>}
      </button>

      {open && position && createPortal(
        <div
          ref={menuRef}
          className={`language-dropdown language-dropdown-${position.placement}${closing ? ' is-closing' : ''}`}
          role="listbox"
          dir={document.documentElement.dir || undefined}
          aria-label={t('قائمة اللغات')}
          aria-hidden={closing || undefined}
          onKeyDown={(e) => {
            // Keyboard: arrows move between the search box and the
            // options (Tab through 57 languages is not navigation);
            // Enter in the search box picks the first match.
            const options = Array.from(
              menuRef.current?.querySelectorAll<HTMLElement>('.language-option') ?? [],
            )
            const active = document.activeElement as HTMLElement | null
            const idx = active ? options.indexOf(active) : -1
            if (e.key === 'ArrowDown' && options.length > 0) {
              e.preventDefault()
              options[Math.min(idx + 1, options.length - 1)].focus()
            } else if (e.key === 'ArrowUp' && idx >= 0) {
              e.preventDefault()
              if (idx === 0) searchRef.current?.focus()
              else options[idx - 1].focus()
            } else if (
              e.key === 'Enter' && idx === -1 && filteredLanguages.length > 0
              && !e.nativeEvent.isComposing
            ) {
              e.preventDefault()
              handleSelect(filteredLanguages[0].code)
            }
          }}
          style={{
            left: position.left,
            width: position.width,
            maxHeight: position.maxHeight,
            top: position.top,
            bottom: position.bottom,
          }}
        >
          <div className="language-search-group">
            <input
              ref={searchRef}
              type="text"
              className="language-search-input"
              placeholder={t('بحث بالاسم أو الرمز...')}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              autoFocus
              aria-label={t('بحث اللغات')}
            />
            {search && (
              <button
                type="button"
                className="language-clear-btn"
                onClick={() => {
                  setSearch('')
                  searchRef.current?.focus()
                }}
                aria-label={t('مسح البحث')}
                title={t('مسح البحث')}
              >
                <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
                  <path d="M5 5l14 14M19 5L5 19" />
                </svg>
              </button>
            )}
          </div>

          <div className="language-options">
            {filteredLanguages.map((l) => (
              <button
                type="button"
                key={l.code}
                className={`language-option ${l.code === current ? 'current' : ''}`}
                onClick={() => handleSelect(l.code)}
                role="option"
                aria-selected={l.code === current}
              >
                <span className="language-name">{l.nativeName}</span>
                <span className="language-code">({l.code})</span>
              </button>
            ))}
          </div>

          {filteredLanguages.length === 0 && (
            <div className="language-empty">
              {t('لا توجد لغات مطابقة')}
            </div>
          )}
        </div>,
        document.body,
      )}
    </div>
  )
}
