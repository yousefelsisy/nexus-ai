import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, act } from '@testing-library/react'
import { LanguageSwitcher } from './LanguageSwitcher'

describe('LanguageSwitcher', () => {
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('opens anchored to its button with inline viewport-safe position', () => {
    const { container } = render(<LanguageSwitcher />)
    fireEvent.click(container.querySelector('.language-btn') as HTMLElement)
    const menu = container.querySelector('.language-dropdown') as HTMLElement
    expect(menu).not.toBeNull()
    expect(menu.className).toContain('language-dropdown-down')
    // Positioned from the button rect (jsdom rect is 0,0), clamped to
    // the viewport margin instead of pinned to a screen corner.
    expect(menu.style.left).toBe('12px')
    expect(menu.style.top).toBe('8px')
    expect(menu.style.width).toBe('320px')
    expect(menu.style.bottom).toBe('')
  })

  it('anchors to the inline-start edge in LTR and RTL (Settings position)', () => {
    const rect = { left: 600, right: 800, top: 200, bottom: 248, width: 200, height: 48, x: 600, y: 200, toJSON: () => ({}) }
    const spy = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(rect as DOMRect)
    try {
      document.documentElement.dir = 'ltr'
      const first = render(<LanguageSwitcher />)
      fireEvent.click(first.container.querySelector('.language-btn') as HTMLElement)
      // LTR: menu left edge aligns with button left edge.
      expect((first.container.querySelector('.language-dropdown') as HTMLElement).style.left).toBe('600px')
      cleanup()
      document.documentElement.dir = 'rtl'
      const second = render(<LanguageSwitcher />)
      fireEvent.click(second.container.querySelector('.language-btn') as HTMLElement)
      // RTL: menu right edge aligns with button right edge (800-320).
      expect((second.container.querySelector('.language-dropdown') as HTMLElement).style.left).toBe('480px')
    } finally {
      spy.mockRestore()
      document.documentElement.dir = ''
    }
  })

  it('shows a centred svg clear (x) button only while searching, and it clears', () => {
    const { container } = render(<LanguageSwitcher />)
    fireEvent.click(container.querySelector('.language-btn') as HTMLElement)
    expect(container.querySelector('.language-clear-btn')).toBeNull()
    const input = screen.getByLabelText('بحث اللغات') as HTMLInputElement
    fireEvent.change(input, { target: { value: 'eng' } })
    const clear = container.querySelector('.language-clear-btn') as HTMLButtonElement
    expect(clear).not.toBeNull()
    expect(clear.type).toBe('button')
    expect(clear.classList.contains('btn')).toBe(false)
    expect(clear.querySelector('svg')).not.toBeNull()
    fireEvent.click(clear)
    expect(input.value).toBe('')
    expect(container.querySelector('.language-clear-btn')).toBeNull()
  })

  it('animates closed before unmounting', () => {
    vi.useFakeTimers()
    const { container } = render(<LanguageSwitcher />)
    const button = container.querySelector('.language-btn') as HTMLElement
    fireEvent.click(button)
    expect(container.querySelector('.language-dropdown')).not.toBeNull()
    fireEvent.click(button)
    const closing = container.querySelector('.language-dropdown') as HTMLElement
    expect(closing.className).toContain('is-closing')
    act(() => {
      vi.advanceTimersByTime(200)
    })
    expect(container.querySelector('.language-dropdown')).toBeNull()
  })
})
