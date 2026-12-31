import { describe, it, expect, vi, afterEach } from 'vitest'
import { copyText } from './clipboard'

// Regression (cycle hunt 2026-12-30 23:33): the LAN copy-address
// button called navigator.clipboard.writeText directly, but that
// API does not exist on insecure origins — including the plain
// http://192.168.x.x LAN address the app itself serves — so copying
// the address always failed exactly where it is used.
describe('copyText', () => {
  afterEach(() => { vi.restoreAllMocks() })

  it('uses the clipboard API when available', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText }, configurable: true,
    })
    await expect(copyText('http://192.168.1.5:8000')).resolves.toBe(true)
    expect(writeText).toHaveBeenCalledWith('http://192.168.1.5:8000')
  })

  it('falls back to execCommand when the clipboard API is absent', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      value: undefined, configurable: true,
    })
    const exec = vi.fn().mockReturnValue(true)
    document.execCommand = exec as typeof document.execCommand
    await expect(copyText('invite-code')).resolves.toBe(true)
    expect(exec).toHaveBeenCalledWith('copy')
    // The temporary textarea is cleaned up.
    expect(document.querySelector('textarea')).toBeNull()
  })

  it('reports failure instead of throwing when both routes fail', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      value: undefined, configurable: true,
    })
    document.execCommand = vi.fn().mockReturnValue(false) as typeof document.execCommand
    await expect(copyText('x')).resolves.toBe(false)
  })
})
