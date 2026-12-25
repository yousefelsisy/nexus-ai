import { useState, useRef, useEffect } from 'react'
import { LANGUAGES, getLocale, setLocale, t } from './index'

export function LanguageSwitcher({ collapsed = false }: { collapsed?: boolean }) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const containerRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)

  const current = getLocale()

  const filteredLanguages = LANGUAGES.filter(l =>
    l.nativeName.toLowerCase().includes(search.toLowerCase()) ||
    l.code.toLowerCase().includes(search.toLowerCase())
  )

  const handleSelect = (code: string) => {
    setLocale(code)
    setOpen(false)
    setSearch('')
  }

  const handleKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape') {
      setOpen(false)
      setSearch('')
    }
  }

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
        setSearch('')
      }
    }

    if (open) {
      document.addEventListener('mousedown', handleClickOutside)
      document.addEventListener('keydown', handleKeyDown)
    }

    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  return (
    <div ref={containerRef} className="language-switcher-container">
      <button
        ref={buttonRef}
        className="btn btn-secondary language-btn"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-label={t('تبديل اللغة')}
      >
        <span aria-hidden="true">🌐</span>
        {!collapsed && <span>{t('اللغة')}</span>}
        {!collapsed && <span className="language-current" aria-label={`${t('اللغة الحالية')}: ${LANGUAGES.find(l => l.code === current)?.nativeName}`}>
          {LANGUAGES.find(l => l.code === current)?.nativeName}
        </span>}
      </button>

      {open && (
        <div className="language-dropdown" role="listbox" aria-label={t('قائمة اللغات')}>
          <div className="language-search-group">
            <input
              type="text"
              className="language-search-input"
              placeholder={t('بحث بالاسم أو الرمز...')}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              autoFocus
              aria-label={t('بحث اللغات')}
            />
            <button
              className="btn btn-secondary language-clear-btn"
              onClick={() => setSearch('')}
              aria-label={t('مسح البحث')}
            >
              ✕
            </button>
          </div>

          <div className="language-options">
            {filteredLanguages.map((l) => (
              <button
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