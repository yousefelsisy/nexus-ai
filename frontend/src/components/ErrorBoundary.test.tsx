import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { ErrorBoundary } from './ErrorBoundary'

afterEach(() => cleanup())

function Boom({ message }: { message: string }): never {
  throw new Error(message)
}

describe('ErrorBoundary chunk-load failure (sweep 2026-12-30 18:54)', () => {
  it('hides the raw asset URL and reloads on Retry', () => {
    const reload = vi.fn()
    Object.defineProperty(window, 'location', {
      value: { ...window.location, reload },
      writable: true,
    })
    vi.spyOn(console, 'error').mockImplementation(() => {})
    render(
      <ErrorBoundary>
        <Boom message="Failed to fetch dynamically imported module: http://127.0.0.1:18884/assets/BudgetsSection-abc.js" />
      </ErrorBoundary>,
    )
    expect(screen.queryByText(/dynamically imported module/)).toBeNull()
    expect(screen.queryByText(/BudgetsSection/)).toBeNull()
    fireEvent.click(screen.getByRole('button'))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  // Sweep 2026-12-31 04:54: backend died mid-use and the lazy
  // section's CSS preload failed with Vite's "Unable to preload
  // CSS for <url>", leaking the internal asset URL verbatim.
  it('hides the CSS preload URL and reloads on Retry', () => {
    const reload = vi.fn()
    Object.defineProperty(window, 'location', {
      value: { ...window.location, reload },
      writable: true,
    })
    vi.spyOn(console, 'error').mockImplementation(() => {})
    render(
      <ErrorBoundary>
        <Boom message="Unable to preload CSS for http://127.0.0.1:19354/assets/officePeople-abc.css" />
      </ErrorBoundary>,
    )
    expect(screen.queryByText(/preload CSS/)).toBeNull()
    expect(screen.queryByText(/officePeople/)).toBeNull()
    fireEvent.click(screen.getByRole('button'))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('still shows other error messages and resets on Retry', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    let shouldThrow = true
    function Flaky() {
      if (shouldThrow) throw new Error('plain failure detail')
      return <p>recovered</p>
    }
    render(
      <ErrorBoundary>
        <Flaky />
      </ErrorBoundary>,
    )
    expect(screen.getByText('plain failure detail')).toBeTruthy()
    shouldThrow = false
    fireEvent.click(screen.getByRole('button'))
    expect(screen.getByText('recovered')).toBeTruthy()
  })
})
