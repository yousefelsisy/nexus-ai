import { apiFetch } from './auth'

// Local-network (LAN) access contract:
//   GET  /lan/status                      -> LanStatus
//   POST /lan/start { port }              -> LanStatus
//   POST /lan/stop                        -> LanStatus
//   GET  /lan/devices                     -> { devices: LanDevice[] } | LanDevice[]
//   POST /lan/devices/{id}/disconnect     -> { ok: true } (shape not relied on)
// Responses are normalized tolerantly (running/enabled/active, address
// lists under a few names) so small backend naming differences do not
// break the page; the canonical field names above are what we send/read
// first.

export type LanState = 'stopped' | 'starting' | 'running' | 'stopping'

export interface LanStatus {
  running: boolean
  /** Explicit backend state machine; transitional states included. */
  state: LanState
  starting: boolean
  stopping: boolean
  /** Monotonic per transition: drop responses with a lower version. */
  stateVersion: number | null
  port: number | null
  addresses: string[]
  https: boolean
  savedHttps: boolean
  certFingerprint: string | null
}

export interface LanDevice {
  id: string
  name: string
  address: string
  connectedAt: string | null
  lastSeen: string | null
  current: boolean
}

type Raw = Record<string, unknown>

const asRecord = (v: unknown): Raw =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Raw) : {}

function pickString(raw: Raw, keys: string[]): string {
  for (const k of keys) {
    const v = raw[k]
    if (typeof v === 'string' && v.trim()) return v.trim()
    if (typeof v === 'number' && Number.isFinite(v)) return String(v)
  }
  return ''
}

function pickPort(raw: Raw): number | null {
  // Backend status: `port` is null while stopped; the owner's chosen
  // port persists as `saved_port` and is what the form should show.
  const v = raw.port ?? raw.listen_port ?? raw.saved_port
  const n = typeof v === 'string' ? Number(v) : v
  return typeof n === 'number' && Number.isInteger(n) && n > 0 && n <= 65535 ? n : null
}

function pickAddresses(raw: Raw): string[] {
  // Backend status sends addresses: [{ip, url, qr_svg}] plus a parallel
  // urls: [...] list. Prefer the full URL and never list the same host
  // twice (once as bare IP, once as URL).
  const urls: string[] = []
  const bare: string[] = []
  const push = (list: string[], v: unknown) => {
    if (typeof v === 'string' && v.trim() && !list.includes(v.trim())) list.push(v.trim())
  }
  for (const k of ['addresses', 'hosts', 'urls', 'interfaces']) {
    const v = raw[k]
    if (!Array.isArray(v)) continue
    for (const item of v) {
      if (typeof item === 'string') {
        push(/^https?:\/\//i.test(item.trim()) ? urls : bare, item)
      } else {
        const rec = asRecord(item)
        const url = pickString(rec, ['url'])
        if (url) push(urls, url)
        else push(bare, pickString(rec, ['address', 'host', 'ip']))
      }
    }
  }
  for (const k of ['address', 'host', 'ip', 'url']) {
    const v = raw[k]
    // The backend's `host` is the bind address ("0.0.0.0" while
    // running), not an address another device can open. Never present
    // an unspecified/loopback host as the LAN address: with no real
    // LAN IP the page truthfully says none is available instead.
    if (typeof v === 'string' && !/^(https?:\/\/)?(0\.0\.0\.0|\[?::\]?|127\.0\.0\.1|localhost)(:\d+)?\/?$/i.test(v.trim())) {
      push(/^https?:\/\//i.test(v.trim()) ? urls : bare, v)
    }
  }
  if (urls.length) return urls
  return bare
}

export function normalizeLanStatus(data: unknown): LanStatus {
  const raw = asRecord(data)
  const nested = asRecord(raw.status ?? raw.lan)
  const merged = { ...nested, ...raw }
  const rawState = typeof merged.state === 'string' ? merged.state.toLowerCase() : ''
  const running =
    merged.running ?? merged.enabled ?? merged.active ?? merged.listening ??
    (rawState ? rawState === 'running' : undefined)
  const isRunning = running === true
  const state: LanState =
    rawState === 'starting' || merged.starting === true ? 'starting'
    : rawState === 'stopping' || merged.stopping === true ? 'stopping'
    : isRunning || rawState === 'running' ? 'running'
    : 'stopped'
  const version = merged.state_version ?? merged.stateVersion
  return {
    running: state === 'running',
    state,
    starting: state === 'starting',
    stopping: state === 'stopping',
    stateVersion: typeof version === 'number' && Number.isFinite(version) ? version : null,
    port: pickPort(merged),
    addresses: pickAddresses(merged),
    https: merged.https === true,
    savedHttps: merged.saved_https === true || merged.https === true,
    certFingerprint: pickString(merged, ['cert_fingerprint']) || null,
  }
}

export function normalizeLanDevices(data: unknown): LanDevice[] {
  const list = Array.isArray(data)
    ? data
    : Array.isArray(asRecord(data).devices)
      ? (asRecord(data).devices as unknown[])
      : []
  return list.map((item, i) => {
    const raw = asRecord(item)
    const address = pickString(raw, ['address', 'ip_address', 'ip', 'host', 'remote_address'])
    return {
      id: pickString(raw, ['id', 'device_id', 'session_id']) || address || `device-${i}`,
      name: pickString(raw, ['name', 'device_name', 'hostname', 'label']) || address,
      address,
      connectedAt: pickString(raw, ['connected_at', 'connectedAt', 'paired_at', 'created_at']) || null,
      lastSeen: pickString(raw, ['last_seen_at', 'last_seen', 'lastSeen', 'last_active_at', 'seen_at']) || null,
      current: raw.current === true || raw.is_current === true || raw.this_device === true,
    }
  })
}

export async function getLanStatus(): Promise<LanStatus> {
  const r = await apiFetch('/lan/status')
  return normalizeLanStatus(await r.json().catch(() => ({})))
}

export async function startLan(port: number, https = false): Promise<LanStatus> {
  const r = await apiFetch('/lan/start', {
    method: 'POST',
    body: JSON.stringify({ port, https }),
  })
  return normalizeLanStatus(await r.json().catch(() => ({})))
}

export async function stopLan(): Promise<LanStatus> {
  const r = await apiFetch('/lan/stop', { method: 'POST' })
  return normalizeLanStatus(await r.json().catch(() => ({})))
}

export async function listLanDevices(): Promise<LanDevice[]> {
  const r = await apiFetch('/lan/devices')
  return normalizeLanDevices(await r.json().catch(() => []))
}

export async function disconnectLanDevice(id: string): Promise<void> {
  await apiFetch(`/lan/devices/${encodeURIComponent(id)}/disconnect`, { method: 'POST' })
}

/**
 * True when `next` is older than what is already shown: a slow
 * status poll must never resurrect "running" after stop (or vice
 * versa). Equal versions are the same transition, safe to apply.
 * A missing version (older backend) never blocks an update.
 */
export function isStaleLanStatus(
  current: Pick<LanStatus, 'stateVersion'> | null,
  next: Pick<LanStatus, 'stateVersion'>,
): boolean {
  return (
    current?.stateVersion != null &&
    next.stateVersion != null &&
    next.stateVersion < current.stateVersion
  )
}
