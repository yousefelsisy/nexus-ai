import { getAccessToken } from './auth'
import { t } from '../i18n'

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000'

export interface RoomItem {
  id: string
  name: string
  x: number
  y: number
  w: number
  h: number
  color?: string
}

export interface DeskItem {
  id: string
  label: string
  x: number
  y: number
  w: number
  h: number
  room_id?: string
  employee_id?: string
}

export interface ZoneItem {
  id: string
  name: string
  x: number
  y: number
  w: number
  h: number
  color?: string
}

export interface OfficeLayoutData {
  schema_version: number
  rooms: RoomItem[]
  desks: DeskItem[]
  zones: ZoneItem[]
}

export interface LayoutPublic {
  id: string
  company_id: string
  schema_version: number
  layout: string
  version: number
  created_at: string
  updated_at: string
}

export interface PresenceItem {
  employee_id: string
  name: string
  title: string
  status: 'working' | 'waiting_approval' | 'waiting_input' | 'blocked' | 'idle' | 'paused'
  status_text: string
  current_task?: {
    id: string
    title: string
    status: string
  } | null
  model_name?: string | null
}

export interface PresenceResponse {
  employees: PresenceItem[]
  unassigned_employees: Array<{ employee_id: string; name: string; role: string }>
}

export interface LayoutWithPresenceResponse {
  schema_version: number
  layout: string
  version: number
  employees_placement: Array<{
    employee_id: string
    desk_id: string
    name: string
    role: string
    desk_position: { x: number; y: number; w: number; h: number }
  }>
  unassigned_employees: Array<{ employee_id: string; name: string; role: string }>
}

export interface AssignBody {
  employee_id: string
  desk_id: string | null
}

export interface LayoutUpdateBody {
  layout: string
  version: number
}

export interface OfficeEvent {
  type: 'presence_snapshot' | 'presence_changed' | 'layout_updated'
  data: {
    company_id: string
    employees?: PresenceItem[]
    version?: number
    layout?: OfficeLayoutData
  }
  timestamp: string
}

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error?.error?.message || error.detail || t("حدث خطأ"))
  }
  return response.json()
}

export async function getOfficeLayout(companyId: string): Promise<LayoutPublic> {
  const response = await fetch(`${API_BASE}/office/${companyId}`, {
    headers: getHeaders(),
  })
  return handle(response)
}

export async function getOfficeLayoutWithPresence(companyId: string): Promise<LayoutWithPresenceResponse> {
  const response = await fetch(`${API_BASE}/office/${companyId}/with-presence`, {
    headers: getHeaders(),
  })
  return handle(response)
}

export async function updateOfficeLayout(companyId: string, body: LayoutUpdateBody): Promise<LayoutPublic> {
  const response = await fetch(`${API_BASE}/office/${companyId}`, {
    method: 'PUT',
    headers: getHeaders(),
    body: JSON.stringify(body),
  })
  return handle(response)
}

export async function assignEmployeeToDesk(companyId: string, body: AssignBody): Promise<{ success: boolean }> {
  const response = await fetch(`${API_BASE}/office/${companyId}/assign`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify(body),
  })
  return handle(response)
}

export async function getOfficePresence(companyId: string): Promise<PresenceResponse> {
  const response = await fetch(`${API_BASE}/office/${companyId}/presence`, {
    headers: getHeaders(),
  })
  return handle(response)
}

export function parseLayout(layoutJson: string): OfficeLayoutData {
  return JSON.parse(layoutJson) as OfficeLayoutData
}

export function serializeLayout(layout: OfficeLayoutData): string {
  return JSON.stringify(layout)
}

export function createEventSource(companyId: string, onMessage: (event: OfficeEvent) => void): EventSource {
  const token = getAccessToken()
  const url = `${API_BASE}/office/${companyId}/events${token ? `?token=${encodeURIComponent(token)}` : ''}`
  const es = new EventSource(url)
  es.onmessage = (e) => {
    try {
      const event = JSON.parse(e.data) as OfficeEvent
      onMessage(event)
    } catch {
      // Ignore parse errors (heartbeats, etc.)
    }
  }
  es.onerror = () => {
    es.close()
  }
  return es
}