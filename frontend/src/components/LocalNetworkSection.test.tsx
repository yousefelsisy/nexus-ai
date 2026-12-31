import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { LocalNetworkSection } from './LocalNetworkSection'
import {
  disconnectLanDevice, getLanStatus, listLanDevices, startLan, stopLan,
} from '../api/lan'
import { createPairingToken } from '../api/pairing'

vi.mock('../api/lan', () => ({
  isStaleLanStatus: (cur: any, next: any) =>
    cur?.stateVersion != null && next?.stateVersion != null &&
    next.stateVersion < cur.stateVersion,
  getLanStatus: vi.fn(),
  startLan: vi.fn(),
  stopLan: vi.fn(),
  listLanDevices: vi.fn(),
  disconnectLanDevice: vi.fn(),
}))
vi.mock('../api/pairing', () => ({ createPairingToken: vi.fn() }))

const stopped = { running: false, state: 'stopped' as const, starting: false, stopping: false, stateVersion: 1, port: null, addresses: [], https: false, savedHttps: false, certFingerprint: null }
const running = { running: true, state: 'running' as const, starting: false, stopping: false, stateVersion: 2, port: 8123, addresses: ['192.168.1.20'], https: false, savedHttps: false, certFingerprint: null }
const device = {
  id: 'dev-1', name: 'Phone', address: '192.168.1.30',
  connectedAt: '2026-12-26T10:00:00Z', lastSeen: '2026-12-26T10:05:00Z',
  current: false,
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.mocked(getLanStatus).mockResolvedValue(stopped)
  vi.mocked(startLan).mockResolvedValue(running)
  vi.mocked(stopLan).mockResolvedValue({ ...stopped, stateVersion: 3 })
  vi.mocked(listLanDevices).mockResolvedValue([device])
  vi.mocked(disconnectLanDevice).mockResolvedValue(undefined)
  vi.mocked(createPairingToken).mockResolvedValue({
    token: 'tok', expires_in: 300, port: 8123, lan: true,
    addresses: ['192.168.1.20'],
    options: [{
      host: '192.168.1.20', port: 8123, payload: 'nexus://pair/tok',
      qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
    }],
  })
})

describe('LocalNetworkSection', () => {
  it('starts LAN on the saved port, shows address + devices, disconnects', async () => {
    localStorage.setItem('nexus-lan-port', '8123')
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    render(<LocalNetworkSection />)

    const start = await screen.findByRole('button', { name: /تشغيل الوصول المحلي|Start local access/ })
    expect((screen.getByLabelText(/المنفذ|Port/) as HTMLInputElement).value).toBe('8123')
    // HTTP warning is always visible, even while stopped.
    expect(screen.getAllByText(/غير مشفّر|not encrypted/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/جدار الحماية|firewall/i).length).toBeGreaterThan(0)

    fireEvent.click(start)
    await waitFor(() => expect(startLan).toHaveBeenCalledWith(8123, false))
    expect(await screen.findByText('http://192.168.1.20:8123')).toBeTruthy()
    expect(localStorage.getItem('nexus-lan-port')).toBe('8123')

    expect(await screen.findByText('Phone')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /^فصل$|^Disconnect$/ }))
    await waitFor(() => expect(disconnectLanDevice).toHaveBeenCalledWith('dev-1'))
  })

  it('keeps pairing QR and can stop when already running', async () => {
    vi.mocked(getLanStatus).mockResolvedValue(running)
    render(<LocalNetworkSection />)

    const generate = await screen.findByRole('button', { name: /إنشاء رمز الربط|إنشاء رمز QR|Create QR code/ })
    fireEvent.click(generate)
    const qr = await screen.findByAltText('nexus://pair/tok')
    expect((qr as HTMLImageElement).src).toContain('data:image/svg+xml')

    fireEvent.click(screen.getByRole('button', { name: /إيقاف الوصول المحلي|Stop local access/ }))
    await waitFor(() => expect(stopLan).toHaveBeenCalled())
    expect(await screen.findByRole('button', { name: /تشغيل الوصول المحلي|Start local access/ })).toBeTruthy()
  })

  it('disables Create QR code when running with no local addresses', async () => {
    vi.mocked(getLanStatus).mockResolvedValue({ ...running, addresses: [] })
    render(<LocalNetworkSection />)
    const generate = await screen.findByRole('button', { name: /إنشاء رمز الربط|إنشاء رمز QR|Create QR code/ })
    await waitFor(() => expect(generate).toBeDisabled())
    expect(screen.getByText(/لا توجد عناوين شبكة محلية|No local network addresses/)).toBeTruthy()
  })

  it('non-admin (403) sees a calm admin-only note, controls disabled, no stuck checking', async () => {
    // Sweep 2026-12-29 16:54: second non-admin user got a red raw
    // "Instance admin only" banner, "Checking status..." forever and
    // an enabled Start button that only failed after clicking.
    vi.mocked(getLanStatus).mockRejectedValue(
      Object.assign(new Error('Instance admin only'), { status: 403 }),
    )
    render(<LocalNetworkSection />)
    expect(await screen.findAllByText(/مسؤول النسخة فقط|instance admin only/)).toBeTruthy()
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /تشغيل الوصول المحلي|Start local access/ })).toBeDisabled(),
    )
    expect(screen.queryByText(/جاري التحقق من الحالة|Checking status/)).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('rejects an invalid port without calling start', async () => {
    render(<LocalNetworkSection />)
    const input = await screen.findByLabelText(/المنفذ|Port/)
    fireEvent.change(input, { target: { value: '80' } })
    fireEvent.click(screen.getByRole('button', { name: /تشغيل الوصول المحلي|Start local access/ }))
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(startLan).not.toHaveBeenCalled()
    // Mega hunt cycle 7: error banner is off-screen on phones;
    // focus lands on the port field.
    expect(document.activeElement).toBe(input)
  })

  it('stop shows stopping, polls to stopped, and drops a stale running poll', async () => {
    const stopping = { ...stopped, state: 'stopping' as const, stopping: true, stateVersion: 4 }
    vi.mocked(getLanStatus)
      .mockResolvedValueOnce(running)
      // Immediate refresh after stop: still stopping.
      .mockResolvedValueOnce(stopping)
      // Fast poll: settled stopped (newer version).
      .mockResolvedValue({ ...stopped, stateVersion: 5 })
    vi.mocked(stopLan).mockResolvedValue(stopping)
    render(<LocalNetworkSection />)
    fireEvent.click(await screen.findByRole('button', { name: /إيقاف الوصول المحلي|Stop local access/ }))
    await waitFor(() => expect(stopLan).toHaveBeenCalled())
    // Truthful transitional label, start not offered mid-stop.
    await waitFor(() => expect(screen.getAllByText(/جاري الإيقاف|Stopping/).length).toBeGreaterThan(0))
    expect(screen.queryByRole('button', { name: /تشغيل الوصول المحلي|Start local access/ })).toBeNull()
    // Poll settles to stopped; start returns.
    expect(await screen.findByRole('button', { name: /تشغيل الوصول المحلي|Start local access/ }, { timeout: 3000 })).toBeTruthy()
  })
})
