import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, act } from '@testing-library/react'
import { LanguageSwitcher, computeMenuPosition } from './LanguageSwitcher'

describe('LanguageSwitcher', () => {
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('opens anchored to its button with inline viewport-safe position', () => {
    const { container } = render(<LanguageSwitcher />)
    fireEvent.click(container.querySelector('.language-btn') as HTMLElement)
    const menu = document.querySelector('.language-dropdown') as HTMLElement
    expect(menu).not.toBeNull()
    expect(menu.className).toContain('language-dropdown-down')
    // Positioned from the button rect (jsdom rect is 0,0), clamped to
    // the viewport margin instead of pinned to a screen corner.
    expect(menu.style.left).toBe('12px')
    expect(menu.style.top).toBe('8px')
    expect(menu.style.width).toBe('320px')
    expect(menu.style.bottom).toBe('')
    // Portalled to body: no transformed ancestor can offset/clip it.
    expect(menu.parentElement).toBe(document.body)
  })

  it('computeMenuPosition: directly under, flips only when needed, RTL + clamp', () => {
    // Settings on tablet portrait: button mid-page -> straight below.
    const down = computeMenuPosition({ left: 300, right: 500, top: 200, bottom: 250 }, 820, 1180, false)
    expect(down).toMatchObject({ left: 300, top: 258, placement: 'down' })
    // Login corner (RTL): right edges aligned, still below.
    const rtl = computeMenuPosition({ left: 620, right: 796, top: 24, bottom: 70 }, 820, 1180, true)
    expect(rtl).toMatchObject({ left: 476, top: 78, placement: 'down' })
    // Near the bottom with room above -> flips up, anchored to button top.
    const up = computeMenuPosition({ left: 100, right: 300, top: 700, bottom: 750 }, 1024, 768, false)
    expect(up.placement).toBe('up')
    expect(up.bottom).toBe(768 - 700 + 8)
    // Partial room below (300px) is usable: no flip just because
    // the full 420px menu would not fit.
    const partial = computeMenuPosition({ left: 100, right: 300, top: 400, bottom: 450 }, 1024, 768, false)
    expect(partial.placement).toBe('down')
    expect(partial.maxHeight).toBeLessThanOrEqual(300)
    // Clamped inside a narrow viewport.
    const clamped = computeMenuPosition({ left: 700, right: 900, top: 100, bottom: 150 }, 820, 1180, false)
    expect(clamped.left + clamped.width).toBeLessThanOrEqual(820 - 12)
  })

  it('anchors to the inline-start edge in LTR and RTL (Settings position)', () => {
    const rect = { left: 600, right: 800, top: 200, bottom: 248, width: 200, height: 48, x: 600, y: 200, toJSON: () => ({}) }
    const spy = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(rect as DOMRect)
    try {
      document.documentElement.dir = 'ltr'
      const first = render(<LanguageSwitcher />)
      fireEvent.click(first.container.querySelector('.language-btn') as HTMLElement)
      // LTR: menu left edge aligns with button left edge.
      expect((document.querySelector('.language-dropdown') as HTMLElement).style.left).toBe('600px')
      cleanup()
      document.documentElement.dir = 'rtl'
      const second = render(<LanguageSwitcher />)
      fireEvent.click(second.container.querySelector('.language-btn') as HTMLElement)
      // RTL: menu right edge aligns with button right edge (800-320).
      expect((document.querySelector('.language-dropdown') as HTMLElement).style.left).toBe('480px')
    } finally {
      spy.mockRestore()
      document.documentElement.dir = ''
    }
  })

  it('shows a centred svg clear (x) button only while searching, and it clears', () => {
    const { container } = render(<LanguageSwitcher />)
    fireEvent.click(container.querySelector('.language-btn') as HTMLElement)
    expect(document.querySelector('.language-clear-btn')).toBeNull()
    const input = screen.getByLabelText('بحث اللغات') as HTMLInputElement
    fireEvent.change(input, { target: { value: 'eng' } })
    const clear = document.querySelector('.language-clear-btn') as HTMLButtonElement
    expect(clear).not.toBeNull()
    expect(clear.type).toBe('button')
    expect(clear.classList.contains('btn')).toBe(false)
    expect(clear.querySelector('svg')).not.toBeNull()
    fireEvent.click(clear)
    expect(input.value).toBe('')
    expect(document.querySelector('.language-clear-btn')).toBeNull()
  })

  it('animates closed before unmounting', () => {
    vi.useFakeTimers()
    const { container } = render(<LanguageSwitcher />)
    const button = container.querySelector('.language-btn') as HTMLElement
    fireEvent.click(button)
    expect(document.querySelector('.language-dropdown')).not.toBeNull()
    fireEvent.click(button)
    const closing = document.querySelector('.language-dropdown') as HTMLElement
    expect(closing.className).toContain('is-closing')
    act(() => {
      vi.advanceTimersByTime(200)
    })
    expect(document.querySelector('.language-dropdown')).toBeNull()
  })
})

describe('LanguageSwitcher keyboard (cycle hunt 2026-12-30 22:56)', () => {
  afterEach(() => { cleanup(); vi.useRealTimers() })
  it('ArrowDown moves from search to first option, ArrowUp returns', () => {
    const { container } = render(<LanguageSwitcher />)
    fireEvent.click(container.querySelector('.language-btn') as HTMLElement)
    const search = document.querySelector('.language-search-input') as HTMLInputElement
    search.focus()
    fireEvent.keyDown(search, { key: 'ArrowDown' })
    const first = document.querySelector('.language-option') as HTMLElement
    expect(document.activeElement).toBe(first)
    fireEvent.keyDown(first, { key: 'ArrowUp' })
    expect(document.activeElement).toBe(search)
  })
})

describe('LanguageSwitcher search (cycle hunt 2026-12-31 00:21)', () => {
  afterEach(() => cleanup())
  it('finds languages by English name and ignores surrounding spaces', () => {
    const { container } = render(<LanguageSwitcher />)
    fireEvent.click(container.querySelector('.language-btn') as HTMLElement)
    const search = document.querySelector('.language-search-input') as HTMLInputElement
    fireEvent.change(search, { target: { value: 'Arabic' } })
    expect(document.querySelectorAll('.language-option').length).toBeGreaterThan(0)
    fireEvent.change(search, { target: { value: ' ar ' } })
    expect(document.querySelectorAll('.language-option').length).toBeGreaterThan(0)
  })
})
