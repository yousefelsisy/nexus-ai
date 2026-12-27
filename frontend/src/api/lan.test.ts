import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from './auth'
import {
  disconnectLanDevice, getLanStatus, listLanDevices, normalizeLanDevices,
  isStaleLanStatus, normalizeLanStatus, startLan, stopLan,
} from './lan'

vi.mock('./auth', () => ({ apiFetch: vi.fn() }))

const jsonResponse = (data: unknown) =>
  ({ json: async () => data }) as unknown as Response

beforeEach(() => vi.clearAllMocks())

describe('lan api contract', () => {
  it('calls the documented endpoints', async () => {
    vi.mocked(apiFetch).mockResolvedValue(
      jsonResponse({ running: true, port: 8000, addresses: ['192.168.1.2'] }))

    await getLanStatus()
    expect(apiFetch).toHaveBeenCalledWith('/lan/status')

    await startLan(8123)
    expect(apiFetch).toHaveBeenCalledWith('/lan/start', {
      method: 'POST', body: JSON.stringify({ port: 8123, https: false }),
    })

    await stopLan()
    expect(apiFetch).toHaveBeenCalledWith('/lan/stop', { method: 'POST' })

    vi.mocked(apiFetch).mockResolvedValue(jsonResponse({ devices: [] }))
    await listLanDevices()
    expect(apiFetch).toHaveBeenCalledWith('/lan/devices')

    await disconnectLanDevice('dev 1/x')
    expect(apiFetch).toHaveBeenCalledWith(
      '/lan/devices/dev%201%2Fx/disconnect', { method: 'POST' })
  })

  it('normalizes status and device shapes tolerantly', () => {
    expect(normalizeLanStatus({ enabled: true, port: '8000', address: '10.0.0.5' }))
      .toEqual({ running: true, state: 'running', starting: false, stopping: false, stateVersion: null, port: 8000, addresses: ['10.0.0.5'], https: false, savedHttps: false, certFingerprint: null })
    expect(normalizeLanStatus(null))
      .toEqual({ running: false, state: 'stopped', starting: false, stopping: false, stateVersion: null, port: null, addresses: [], https: false, savedHttps: false, certFingerprint: null })
    expect(normalizeLanDevices([
      { device_id: 'a', device_name: 'Tablet', ip: '10.0.0.6', is_current: true },
    ])).toEqual([{
      id: 'a', name: 'Tablet', address: '10.0.0.6',
      connectedAt: null, lastSeen: null, current: true,
    }])
  })

  it('reads the real backend status/device field names', () => {
    // GET /lan/status while running: addresses are {ip,url,qr_svg}
    // objects with a parallel urls list — no ip+url duplicates.
    expect(normalizeLanStatus({
      running: true, enabled: true, port: 8123, saved_port: 8123,
      addresses: [{ ip: '192.168.1.20', url: 'http://192.168.1.20:8123', qr_svg: '<svg/>' }],
      urls: ['http://192.168.1.20:8123'],
      lan_ips: ['192.168.1.20'],
    })).toEqual({
      running: true, state: 'running', starting: false, stopping: false, stateVersion: null,
      port: 8123, addresses: ['http://192.168.1.20:8123'],
      https: false, savedHttps: false, certFingerprint: null,
    })
    // Running with no LAN IP detected: host is the 0.0.0.0 bind
    // address and must not be presented as an openable address.
    expect(normalizeLanStatus({
      running: true, state: 'running', host: '0.0.0.0', port: 8123,
      addresses: [], urls: [], lan_ips: [],
    }).addresses).toEqual([])
    // While stopped, port is null and saved_port is the chosen port.
    expect(normalizeLanStatus({
      running: false, port: null, saved_port: 8123, addresses: [], urls: [],
    })).toEqual({ running: false, state: 'stopped', starting: false, stopping: false, stateVersion: null, port: 8123, addresses: [], https: false, savedHttps: false, certFingerprint: null })
    // GET /lan/devices rows: ip_address / last_seen_at / current.
    expect(normalizeLanDevices({ devices: [{
      id: 's1', user_email: 'a@example.com', ip_address: '192.168.1.30',
      user_agent: 'PhoneBrowser/1.0',
      created_at: '2026-12-26T10:00:00', last_seen_at: '2026-12-26T10:05:00',
      current: true,
    }], count: 1 })).toEqual([{
      id: 's1', name: '192.168.1.30', address: '192.168.1.30',
      connectedAt: '2026-12-26T10:00:00', lastSeen: '2026-12-26T10:05:00',
      current: true,
    }])
  })

  it('reads state/starting/stopping/state_version and drops stale', () => {
    const stopping = normalizeLanStatus({
      state: 'stopping', stopping: true, running: false, enabled: false,
      state_version: 7, port: null, saved_port: 8123, addresses: [],
    })
    expect(stopping).toMatchObject({
      running: false, state: 'stopping', stopping: true, starting: false, stateVersion: 7,
    })
    const starting = normalizeLanStatus({ state: 'starting', starting: true, state_version: 8 })
    expect(starting).toMatchObject({ running: false, state: 'starting', starting: true })
    // Older poll (lower version) is stale; same/newer applies.
    expect(isStaleLanStatus(stopping, normalizeLanStatus({ state: 'running', running: true, state_version: 6 }))).toBe(true)
    expect(isStaleLanStatus(stopping, stopping)).toBe(false)
    expect(isStaleLanStatus(stopping, starting)).toBe(false)
    expect(isStaleLanStatus(null, stopping)).toBe(false)
    expect(isStaleLanStatus(stopping, normalizeLanStatus({ running: true }))).toBe(false)
  })
})
