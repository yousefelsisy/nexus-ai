import { authFetch, getAccessToken } from './auth'
export interface ToolManifest {
  name: string
  description: string
  parameters: Record<string, unknown>
  permissions: string[]
  risk: string
  source: string
}

export interface GrantCreate {
  employee_id: string
  tool_name: string
  constraints?: Record<string, unknown>
}

export interface GrantUpdate {
  constraints?: Record<string, unknown> | null
}

export interface GrantPublic {
  id: string
  employee_id: string
  company_id: string
  owner_user_id: string
  tool_name: string
  constraints: string | null
  created_at: string
}

export interface ExecuteRequest {
  employee_id: string
  tool_name: string
  args: Record<string, unknown>
  task_id?: string
}

export interface ExecuteResponse {
  ok: boolean
  result?: Record<string, unknown>
  error?: string
  execution_id: string
  duration_ms: number
}

export interface ExecutionPublic {
  id: string
  company_id: string
  employee_id: string
  task_id: string | null
  tool_name: string
  args_json: string
  result_json: string | null
  status: string
  error: string | null
  duration_ms: number
  created_at: string
}

export interface McpServerCreate {
  name: string
  transport: 'stdio' | 'http'
  command?: string
  args?: string[]
  url?: string
  secret_ref?: string
  enabled: boolean
}

export interface McpServerUpdate {
  name?: string
  transport?: 'stdio' | 'http'
  command?: string
  args?: string[]
  url?: string
  secret_ref?: string
  enabled?: boolean
}

export interface McpServerPublic {
  id: string
  company_id: string
  owner_user_id: string
  name: string
  transport: string
  command: string | null
  args: string | null
  url: string | null
  secret_ref: string | null
  enabled: boolean
  created_at: string
}

export interface DiscoveredTool {
  name: string
  description: string
  parameters: Record<string, unknown>
  source: string
}

export interface DiscoverResponse {
  server_id: string
  server_name: string
  tools: DiscoveredTool[]
  error: string | null
}

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

function getHeaders(): Record<string, string> {
  const token = getAccessToken()
  return {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

export async function listTools(employeeId?: string): Promise<ToolManifest[]> {
  const params = employeeId ? `?employee_id=${encodeURIComponent(employeeId)}` : ''
  const response = await authFetch(`${API_BASE}/tools${params}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list tools')
  }

  return response.json()
}

export async function listGrants(companyId: string, employeeId?: string): Promise<GrantPublic[]> {
  const params = new URLSearchParams({ company_id: companyId })
  if (employeeId) params.append('employee_id', employeeId)
  const response = await authFetch(`${API_BASE}/tools/grants?${params}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list grants')
  }

  return response.json()
}

export async function createGrant(companyId: string, grant: GrantCreate): Promise<GrantPublic> {
  const response = await authFetch(`${API_BASE}/tools/grants?company_id=${companyId}`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify(grant),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to create grant')
  }

  return response.json()
}

export async function updateGrant(companyId: string, grantId: string, grant: GrantUpdate): Promise<GrantPublic> {
  const response = await authFetch(`${API_BASE}/tools/grants/${grantId}?company_id=${companyId}`, {
    method: 'PATCH',
    headers: getHeaders(),
    body: JSON.stringify(grant),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to update grant')
  }

  return response.json()
}

export async function deleteGrant(companyId: string, grantId: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/tools/grants/${grantId}?company_id=${companyId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to delete grant')
  }
}

export async function listExecutions(
  companyId: string,
  employeeId?: string,
  limit: number = 100
): Promise<ExecutionPublic[]> {
  const params = new URLSearchParams({ company_id: companyId, limit: limit.toString() })
  if (employeeId) params.append('employee_id', employeeId)
  const response = await authFetch(`${API_BASE}/tools/executions?${params}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list executions')
  }

  return response.json()
}

export async function listMcpServers(companyId: string): Promise<McpServerPublic[]> {
  const response = await authFetch(`${API_BASE}/tools/mcp-servers?company_id=${companyId}`, {
    headers: getHeaders(),
  })

  if (!response.ok) {
    throw new Error('Failed to list MCP servers')
  }

  return response.json()
}

export async function createMcpServer(companyId: string, server: McpServerCreate): Promise<McpServerPublic> {
  const response = await authFetch(`${API_BASE}/tools/mcp-servers?company_id=${companyId}`, {
    method: 'POST',
    headers: getHeaders(),
    body: JSON.stringify(server),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to create MCP server')
  }

  return response.json()
}

export async function deleteMcpServer(companyId: string, serverId: string): Promise<void> {
  const response = await authFetch(`${API_BASE}/tools/mcp-servers/${serverId}?company_id=${companyId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to delete MCP server')
  }
}

export async function discoverMcpServer(companyId: string, serverId: string): Promise<DiscoverResponse> {
  const response = await authFetch(`${API_BASE}/tools/mcp-servers/${serverId}/discover?company_id=${companyId}`, {
    method: 'POST',
    headers: getHeaders(),
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to discover MCP tools')
  }

  return response.json()
}