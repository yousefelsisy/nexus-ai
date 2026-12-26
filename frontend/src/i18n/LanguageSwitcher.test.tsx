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
