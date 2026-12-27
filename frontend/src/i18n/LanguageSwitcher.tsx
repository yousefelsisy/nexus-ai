import { useState, useRef, useEffect, useLayoutEffect, useCallback } from 'react'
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
  const closeTimerRef = useRef<number | null>(null)

  const current = getLocale()

  const filteredLanguages = LANGUAGES.filter(l =>
    l.nativeName.toLowerCase().includes(search.toLowerCase()) ||
    l.code.toLowerCase().includes(search.toLowerCase())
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

  // Anchor the menu to its button (fixed positioning so the sidebar's
  // overflow clipping cannot cut it off), flip above the button when
  // there is not enough room below, and clamp inside the viewport.
  const updatePosition = useCallback(() => {
    const button = buttonRef.current
    if (!button) return
    const rect = button.getBoundingClientRect()
    const viewportWidth = window.innerWidth
    const viewportHeight = window.innerHeight
    const width = Math.min(MENU_WIDTH, viewportWidth - VIEWPORT_MARGIN * 2)
    // Align the menu's inline-start edge with the button's inline-start
    // edge, then clamp. Inline-start is the left edge in LTR and the
    // right edge in RTL, so in Arabic the menu opens leftwards from a
    // button sitting on the right (Settings/login) instead of being
    // pushed off-screen and clamped away from its button.
    const isRtl = document.documentElement.dir === 'rtl'
    const preferredLeft = isRtl ? rect.right - width : rect.left
    const left = Math.min(
      Math.max(preferredLeft, VIEWPORT_MARGIN),
      Math.max(VIEWPORT_MARGIN, viewportWidth - width - VIEWPORT_MARGIN),
    )
    const spaceBelow = viewportHeight - rect.bottom - MENU_GAP - VIEWPORT_MARGIN
    const spaceAbove = rect.top - MENU_GAP - VIEWPORT_MARGIN
    if (spaceBelow >= Math.min(MENU_MAX_HEIGHT, spaceAbove) || spaceBelow >= spaceAbove) {
      setPosition({
        left,
        width,
        top: rect.bottom + MENU_GAP,
        maxHeight: Math.max(160, Math.min(MENU_MAX_HEIGHT, spaceBelow)),
        placement: 'down',
      })
    } else {
      setPosition({
        left,
        width,
        bottom: viewportHeight - rect.top + MENU_GAP,
        maxHeight: Math.max(160, Math.min(MENU_MAX_HEIGHT, spaceAbove)),
        placement: 'up',
      })
    }
  }, [])

  useLayoutEffect(() => {
    if (!open) return
    updatePosition()
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [open, updatePosition])

  useEffect(() => {
    if (!open) return
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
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

      {open && position && (
        <div
          className={`language-dropdown language-dropdown-${position.placement}${closing ? ' is-closing' : ''}`}
          role="listbox"
          dir={document.documentElement.dir || undefined}
          aria-label={t('قائمة اللغات')}
          aria-hidden={closing || undefined}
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
        </div>
      )}
    </div>
  )
}
