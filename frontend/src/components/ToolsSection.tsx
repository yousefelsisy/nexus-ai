import { useState, useEffect, useMemo, useRef } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import { useModalFocus } from '../shared/modalFocus'
import {
  listTools,
  listGrants,
  createGrant,
  updateGrant,
  deleteGrant,
  listExecutions,
  listMcpServers,
  createMcpServer,
  deleteMcpServer,
  discoverMcpServer,
  ToolManifest,
  GrantPublic,
  GrantCreate,
  ExecutionPublic,
  McpServerPublic,
  McpServerCreate,
  DiscoverResponse,
} from '../api/tools'
import { listEmployees, EmployeePublic } from '../api/employees'
import {t, formatDateTime, tDynamic } from '../i18n'

interface ToolsSectionProps {
  companyId: string
}

const RISK_LABELS: Record<string, string> = {
  low: "منخفض",
  medium: "متوسط",
  high: "عالي",
}

const STATUS_LABELS: Record<string, string> = {
  success: "ناجح",
  denied: "مرفوض",
  error: "خطأ",
  timeout: "انتهت المهلة",
}

const STATUS_CLASSES: Record<string, string> = {
  success: 'status-completed',
  denied: 'status-error',
  error: 'status-error',
  timeout: 'status-warning',
}

export function ToolsSection({ companyId }: ToolsSectionProps) {
  const [tools, setTools] = useState<ToolManifest[]>([])
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [grants, setGrants] = useState<GrantPublic[]>([])
  const [executions, setExecutions] = useState<ExecutionPublic[]>([])
  const [mcpServers, setMcpServers] = useState<McpServerPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [hasLoaded, setHasLoaded] = useState(false)
  const seqRef = useRef(0)

  // Tool grants form state
  const [showGrantForm, setShowGrantForm] = useState(false)
  const [grantEmployeeId, setGrantEmployeeId] = useState('')
  const [grantToolName, setGrantToolName] = useState('')
  const [grantConstraints, setGrantConstraints] = useState('')
  // Filesystem/web access is the admin's explicit choice: restricted
  // (default, listed folders/domains only) or full permission.
  const [grantAccess, setGrantAccess] = useState<'restricted' | 'full'>('restricted')
  const [grantScope, setGrantScope] = useState('')
  const [grantError, setGrantError] = useState<string | null>(null)
  // Grant being edited (same form, prefilled); null = creating.
  const [editingGrant, setEditingGrant] = useState<GrantPublic | null>(null)

  // MCP server form state
  const [showMcpForm, setShowMcpForm] = useState(false)
  const [mcpName, setMcpName] = useState('')
  const [mcpTransport, setMcpTransport] = useState<'stdio' | 'http'>('stdio')
  const [mcpCommand, setMcpCommand] = useState('')
  const [mcpArgs, setMcpArgs] = useState('')
  const [mcpUrl, setMcpUrl] = useState('')
  const [mcpError, setMcpError] = useState<string | null>(null)

  // MCP discover state
  const [discoveredTools, setDiscoveredTools] = useState<{ serverId: string; tools: any[]; error: string | null } | null>(null)

  const loadData = async () => {
    const seq = ++seqRef.current
    const forCompany = companyId
    setLoading(true)
    // Settled per list: one failing endpoint must not blank the rest,
    // and a failed refetch keeps the previous data on screen.
    const [toolsData, employeesData, grantsData, executionsData, mcpServersData] =
      await Promise.allSettled([
        listTools(),
        listEmployees(forCompany),
        listGrants(forCompany),
        listExecutions(forCompany),
        listMcpServers(forCompany),
      ])
    if (seqRef.current !== seq) return
    if (toolsData.status === 'fulfilled') setTools(toolsData.value)
    if (employeesData.status === 'fulfilled') setEmployees(employeesData.value)
    if (grantsData.status === 'fulfilled') setGrants(grantsData.value)
    if (executionsData.status === 'fulfilled') setExecutions(executionsData.value)
    if (mcpServersData.status === 'fulfilled') setMcpServers(mcpServersData.value)
    const failed = [toolsData, employeesData, grantsData, executionsData, mcpServersData]
      .some(r => r.status === 'rejected')
    setError(failed ? t("فشل تحميل البيانات") : null)
    setHasLoaded(true)
    setLoading(false)
  }

  const grantOverlayRef = useModalFocus(showGrantForm)
  const mcpOverlayRef = useModalFocus(showMcpForm)
  const discoveredOverlayRef = useModalFocus(!!discoveredTools)

  // Escape closes whichever Tools modal is open, like the other
  // sections' dialogs (grant / MCP server / discovered tools).
  useEffect(() => {
    if (!showGrantForm && !showMcpForm && !discoveredTools) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setShowGrantForm(false)
      setEditingGrant(null)
      setShowMcpForm(false)
      setDiscoveredTools(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [showGrantForm, showMcpForm, discoveredTools])

  useEffect(() => {
    seqRef.current += 1
    setHasLoaded(false)
    setEmployees([]); setGrants([]); setExecutions([]); setMcpServers([])
    setGrantEmployeeId(''); setDiscoveredTools(null)
    loadData()
  }, [companyId])

  const handleCreateGrant = async () => {
    if (!grantEmployeeId || !grantToolName) {
      setGrantError(t("اختر موظفاً وأداة"))
      document.getElementById(!grantEmployeeId ? 'grant-employee' : 'grant-tool')?.focus()
      return
    }

    const isFilesystem = grantToolName.startsWith('filesystem.')
    const isWeb = grantToolName.startsWith('web.')
    const scopeItems = grantScope.split(/[\n,]/).map(v => v.trim()).filter(Boolean)
    if ((isFilesystem || isWeb) && grantAccess === 'restricted' && scopeItems.length === 0) {
      setGrantError(isFilesystem
        ? t("اكتب مجلداً واحداً على الأقل، أو اختر الصلاحية الكاملة")
        : t("اكتب نطاقاً واحداً على الأقل، أو اختر الصلاحية الكاملة"))
      document.getElementById('grant-scope')?.focus()
      return
    }

    try {
      setGrantError(null)
      const constraints = isFilesystem || isWeb
        ? (grantAccess === 'full'
          ? { access: 'full' }
          : { access: 'restricted', [isFilesystem ? 'paths' : 'domains']: scopeItems })
        : (grantConstraints.trim() ? JSON.parse(grantConstraints) : undefined)
      if (editingGrant) {
        const grant = await updateGrant(companyId, editingGrant.id, { constraints: constraints ?? null })
        setGrants(prev => prev.map(g => g.id === grant.id ? grant : g))
        notify('success', t("تم تحديث الصلاحية"))
      } else {
        const grant = await createGrant(companyId, {
          employee_id: grantEmployeeId,
          tool_name: grantToolName,
          constraints,
        })
        setGrants(prev => [grant, ...prev.filter(g => g.id !== grant.id)])
        notify('success', t("تم منح الصلاحية"))
      }
      setShowGrantForm(false)
      setEditingGrant(null)
      setGrantEmployeeId('')
      setGrantToolName('')
      setGrantConstraints('')
      setGrantAccess('restricted')
      setGrantScope('')
    } catch (err) {
      setGrantError(friendlyError(err, editingGrant ? t("فشل تحديث المنح") : t("فشل إنشاء المنح")))
    }
  }

  const closeGrantForm = () => {
    setShowGrantForm(false)
    setEditingGrant(null)
    setGrantError(null)
  }

  // Prefill the same access-choice form from the grant's stored
  // constraints (legacy grants without an access key are restricted
  // to their listed folders/domains).
  const openEditGrant = (grant: GrantPublic) => {
    let parsed: any = {}
    try { parsed = grant.constraints ? JSON.parse(grant.constraints) : {} } catch { parsed = {} }
    setEditingGrant(grant)
    setGrantEmployeeId(grant.employee_id)
    setGrantToolName(grant.tool_name)
    setGrantError(null)
    if (grant.tool_name.startsWith('filesystem.') || grant.tool_name.startsWith('web.')) {
      const items = grant.tool_name.startsWith('filesystem.') ? parsed.paths : parsed.domains
      setGrantAccess(parsed.access === 'full' ? 'full' : 'restricted')
      setGrantScope(Array.isArray(items) ? items.join('\n') : '')
      setGrantConstraints('')
    } else {
      setGrantAccess('restricted')
      setGrantScope('')
      setGrantConstraints(grant.constraints || '')
    }
    setShowGrantForm(true)
  }

  const handleDeleteGrant = async (grantId: string, label?: string) => {
    if (!window.confirm(`${t("سحب المنح")}${label ? `: ${label}` : ''}\n${t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء.")}`)) return
    try {
      await deleteGrant(companyId, grantId)
      notify('success', t("تم سحب الصلاحية"))
      setGrants(prev => prev.filter(g => g.id !== grantId))
    } catch (err) {
      setError(friendlyError(err, t("فشل حذف المنح")))
    }
  }

  const handleCreateMcpServer = async () => {
    if (!mcpName.trim() || (mcpTransport === 'stdio' && !mcpCommand.trim()) || (mcpTransport === 'http' && !mcpUrl.trim())) {
      setMcpError(t("املأ جميع الحقول المطلوبة"))
      document.getElementById(!mcpName.trim() ? 'mcp-name' : mcpTransport === 'stdio' ? 'mcp-command' : 'mcp-url')?.focus()
      return
    }

    try {
      setMcpError(null)
      const serverData: McpServerCreate = {
        name: mcpName.trim(),
        transport: mcpTransport,
        enabled: true,
      }
      if (mcpTransport === 'stdio') {
        serverData.command = mcpCommand.trim()
        serverData.args = mcpArgs.trim() ? mcpArgs.split(',').map(s => s.trim()) : []
      } else {
        serverData.url = mcpUrl.trim()
      }
      const server = await createMcpServer(companyId, serverData)
      setMcpServers(prev => [server, ...prev.filter(m => m.id !== server.id)])
      setShowMcpForm(false)
      setMcpName('')
      setMcpCommand('')
      setMcpArgs('')
      setMcpUrl('')
    } catch (err) {
      setMcpError(friendlyError(err, t("فشل إنشاء خادم MCP")))
    }
  }

  const handleDeleteMcpServer = async (serverId: string) => {
    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
    try {
      await deleteMcpServer(companyId, serverId)
      setMcpServers(prev => prev.filter(s => s.id !== serverId))
    } catch (err) {
      setError(friendlyError(err, t("فشل حذف خادم MCP")))
    }
  }

  const handleDiscoverMcpServer = async (serverId: string) => {
    try {
      const result = await discoverMcpServer(companyId, serverId)
      setDiscoveredTools({ serverId, tools: result.tools, error: result.error })
    } catch (err) {
      setDiscoveredTools({ serverId, tools: [], error: friendlyError(err, t("فشل اكتشاف الأدوات")) })
    }
  }

  const closeDiscoveredTools = () => {
    setDiscoveredTools(null)
  }

  const riskClass = (risk: string) => {
    switch (risk) {
      case 'low': return 'status-completed'
      case 'medium': return 'status-warning'
      case 'high': return 'status-error'
      default: return 'status-unknown'
    }
  }

  const statusClass = (status: string) => STATUS_CLASSES[status] || 'status-unknown'
  const statusLabel = (status: string) => STATUS_LABELS[status] ? t(STATUS_LABELS[status]) : status

  const grantScopeLabel = (grant: GrantPublic): string | null => {
    if (!grant.tool_name.startsWith('filesystem.') && !grant.tool_name.startsWith('web.')) return null
    let parsed: any = {}
    try { parsed = grant.constraints ? JSON.parse(grant.constraints) : {} } catch { return null }
    if (parsed.access === 'full') return t("صلاحية كاملة")
    const items = grant.tool_name.startsWith('filesystem.') ? parsed.paths : parsed.domains
    return Array.isArray(items) && items.length
      ? `${t("مقيّدة:")} ${items.join(`${t("،")} `)}`
      : t("مقيّدة")
  }

  const builtInTools = useMemo(() => tools.filter(t => t.source === 'builtin'), [tools])
  const mcpTools = useMemo(() => tools.filter(t => t.source === 'mcp'), [tools])

  if (loading && tools.length === 0) {
    return <div className="section-loading">{t("جاري التحميل...")}</div>
  }

  return (
    <section className="section tools-section">
      <div className="section-header"><h2>{t("الأدوات")}</h2></div>
      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadData}>{t("إعادة المحاولة")}</button>
        </div>
      )}
      {loading && hasLoaded && <p className="section-loading" role="status">{t("جاري التحميل...")}</p>}

      {/* Tool List */}
      <div className="card" style={{ marginBottom: 'var(--spacing-lg)', padding: 'var(--spacing-lg)' }}>
        <h3>{t("الأدوات المتاحة")}</h3>
        {builtInTools.length > 0 && (
          <div>
            <h4 style={{ marginBottom: 'var(--spacing-sm)', color: 'var(--color-text-secondary)' }}>{t("أدوات مدمجة")}</h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
              {builtInTools.map((tool) => (
                <div key={tool.name} className="tool-card" style={{ padding: 'var(--spacing-md)', border: '1px solid var(--color-border)', borderRadius: 'var(--border-radius)', background: 'var(--color-bg-primary)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--spacing-xs)' }}>
                    <div>
                      <strong>{tool.name}</strong>
                      <span className="status-badge" style={{ marginInlineStart: 'var(--spacing-sm)', fontSize: '0.82rem' }}>{tool.source === 'builtin' ? t("مدمجة") : tool.source}</span>
                    </div>
                    <span className={`status-badge ${riskClass(tool.risk)}`}>{RISK_LABELS[tool.risk] ? t(RISK_LABELS[tool.risk]) : tool.risk}</span>
                  </div>
                  <p style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem', marginBottom: 'var(--spacing-xs)' }}>{tDynamic(tool.description)}</p>
                  <details style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                    <summary>{t("المعاملات")}</summary>
                    <pre style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', marginTop: 'var(--spacing-xs)', background: 'var(--color-bg-secondary)', padding: 'var(--spacing-xs)', borderRadius: 'var(--border-radius)' }}>
                      {JSON.stringify(tool.parameters, null, 2)}
                    </pre>
                  </details>
                </div>
              ))}
            </div>
          </div>
        )}
        {mcpTools.length > 0 && (
          <div style={{ marginTop: 'var(--spacing-lg)' }}>
            <h4 style={{ marginBottom: 'var(--spacing-sm)', color: 'var(--color-text-secondary)' }}>{t("أدوات MCP")}</h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
              {mcpTools.map((tool) => (
                <div key={tool.name} className="tool-card" style={{ padding: 'var(--spacing-md)', border: '1px solid var(--color-border)', borderRadius: 'var(--border-radius)', background: 'var(--color-bg-primary)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--spacing-xs)' }}>
                    <div>
                      <strong>{tool.name}</strong>
                      <span className="status-badge" style={{ marginInlineStart: 'var(--spacing-sm)', fontSize: '0.82rem' }}>{tool.source === 'builtin' ? t("مدمجة") : tool.source}</span>
                    </div>
                    <span className={`status-badge ${riskClass(tool.risk)}`}>{RISK_LABELS[tool.risk] ? t(RISK_LABELS[tool.risk]) : tool.risk}</span>
                  </div>
                  <p style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem', marginBottom: 'var(--spacing-xs)' }}>{tDynamic(tool.description)}</p>
                </div>
              ))}
            </div>
          </div>
        )}
        {hasLoaded && !error && builtInTools.length === 0 && mcpTools.length === 0 && (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>{t("لا توجد أدوات متاحة")}</p>
        )}
      </div>

      {/* Tool Grants */}
      <div className="card" style={{ marginBottom: 'var(--spacing-lg)', padding: 'var(--spacing-lg)' }}>
        <div className="section-header">
          <h3>{t("منح الأدوات")}</h3>
          <button className="btn btn-primary" onClick={() => {
            setEditingGrant(null); setGrantEmployeeId(''); setGrantToolName('')
            setGrantAccess('restricted'); setGrantScope(''); setGrantConstraints('')
            setGrantError(null); setShowGrantForm(true)
          }}>
            {t("منح أداة")}
          </button>
        </div>

        {showGrantForm && (
          <div ref={grantOverlayRef} className="modal-overlay" onClick={closeGrantForm} role="dialog" aria-modal="true" aria-label={editingGrant ? t("تعديل منح الأداة") : t("منح أداة لموظف")}>
            <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '500px' }}>
              <h3>{editingGrant ? t("تعديل منح الأداة") : t("منح أداة لموظف")}</h3>
              {grantError && <div className="error-message small">{grantError}</div>}
              <div className="form-group">
                <label htmlFor="grant-employee">{t("الموظف")}</label>
                <select
                  id="grant-employee"
                  disabled={!!editingGrant}
                  value={grantEmployeeId}
                  onChange={e => setGrantEmployeeId(e.target.value)}
                  style={{ width: '100%' }}
                >
                  <option value="">{t("اختر موظفاً")}</option>
                  {employees.map(e => (
                    <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
                  ))}
                </select>
              </div>
              <div className="form-group">
                <label htmlFor="grant-tool">{t("الأداة")}</label>
                <select
                  id="grant-tool"
                  disabled={!!editingGrant}
                  value={grantToolName}
                  onChange={e => setGrantToolName(e.target.value)}
                  style={{ width: '100%' }}
                >
                  <option value="">{t("اختر أداة")}</option>
                  {tools.map(t => (
                    <option key={t.name} value={t.name}>{t.name} ({t.source})</option>
                  ))}
                </select>
              </div>
              {(grantToolName.startsWith('filesystem.') || grantToolName.startsWith('web.')) ? (
                <div className="form-group">
                  <label>{t("مستوى الصلاحية")}</label>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
                    <label style={{ display: 'flex', gap: 'var(--spacing-sm)', alignItems: 'flex-start', cursor: 'pointer' }}>
                      <input type="radio" name="grant-access" checked={grantAccess === 'restricted'} onChange={() => setGrantAccess('restricted')} />
                      <span>
                        <strong>{t("مقيّدة (الافتراضي)")}</strong>
                        <span style={{ display: 'block', color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
                          {grantToolName.startsWith('filesystem.')
                            ? t("الموظف يصل فقط إلى المجلدات التي تحددها.")
                            : t("الموظف يصل فقط إلى النطاقات التي تحددها.")}
                        </span>
                      </span>
                    </label>
                    <label style={{ display: 'flex', gap: 'var(--spacing-sm)', alignItems: 'flex-start', cursor: 'pointer' }}>
                      <input type="radio" name="grant-access" checked={grantAccess === 'full'} onChange={() => setGrantAccess('full')} />
                      <span>
                        <strong>{t("صلاحية كاملة")}</strong>
                        <span style={{ display: 'block', color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
                          {grantToolName.startsWith('filesystem.')
                            ? t("الموظف يصل إلى أي مجلد على الجهاز. ملفات الأسرار وكلمات المرور تظل محظورة دائماً.")
                            : t("الموظف يصل إلى أي موقع عام. عناوين الشبكة الداخلية تظل محظورة دائماً.")}
                        </span>
                      </span>
                    </label>
                  </div>
                  {grantAccess === 'restricted' && (
                    <textarea
                      id="grant-scope"
                      aria-label={grantToolName.startsWith('filesystem.') ? t("المجلدات المسموحة") : t("النطاقات المسموحة")}
                      value={grantScope}
                      onChange={e => setGrantScope(e.target.value)}
                      placeholder={grantToolName.startsWith('filesystem.')
                        ? t("مجلد في كل سطر، مثال: /home/user/docs")
                        : t("نطاق في كل سطر، مثال: example.com")}
                      rows={3}
                      style={{ marginTop: 'var(--spacing-sm)', fontFamily: 'monospace', fontSize: '0.85rem', width: '100%' }}
                    />
                  )}
                </div>
              ) : grantToolName ? (
                <div className="form-group">
                  <label>{t("القيود (JSON) - اختياري")}</label>
                  <textarea
                    value={grantConstraints}
                    onChange={e => setGrantConstraints(e.target.value)}
                    placeholder={t("مثال: {\"paths\": [\"/home/user/docs\"], \"domains\": [\"example.com\"]}")}
                    rows={3}
                    style={{ fontFamily: 'monospace', fontSize: '0.8rem' }}
                  />
                </div>
              ) : null}
              <div className="modal-actions">
                <button className="btn btn-secondary" onClick={closeGrantForm}>{t("إلغاء")}</button>
                <button className="btn btn-primary" onClick={handleCreateGrant}>{editingGrant ? t("حفظ") : t("منح")}</button>
              </div>
            </div>
          </div>
        )}

        {grants.length === 0 && !showGrantForm && (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>{t("لا توجد منح أدوات")}</p>
        )}

        {grants.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
            {grants.map((grant) => {
              const employee = employees.find(e => e.id === grant.employee_id)
              const tool = tools.find(t => t.name === grant.tool_name)
              return (
                <div key={grant.id} className="grant-card" style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--spacing-sm)', justifyContent: 'space-between', alignItems: 'center', padding: 'var(--spacing-md)', border: '1px solid var(--color-border)', borderRadius: 'var(--border-radius)', background: 'var(--color-bg-primary)' }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)', marginBottom: 'var(--spacing-xs)' }}>
                      <strong>{employee?.name || grant.employee_id}</strong>
                      <span className="status-badge" style={{ fontSize: '0.82rem' }}>{tool?.source || 'builtin'}</span>
                    </div>
                    <div style={{ fontSize: '0.875rem', color: 'var(--color-text-secondary)' }}>
                      {tool?.name || grant.tool_name}
                      {grantScopeLabel(grant)
                        ? <span className="status-badge" style={{ marginInlineStart: 'var(--spacing-sm)', fontSize: '0.82rem', whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{grantScopeLabel(grant)}</span>
                        : grant.constraints && <span style={{ marginRight: 'var(--spacing-sm)' }}>{t("| القيود:") + ' '}{grant.constraints}</span>}
                    </div>
                    <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>{t("تم الإنشاء:") + ' '}{formatDateTime(grant.created_at)}</div>
                  </div>
                  <div style={{ display: 'flex', gap: 'var(--spacing-xs)', flexShrink: 0 }}>
                    <button className="btn btn-secondary" onClick={() => openEditGrant(grant)} style={{ padding: 'var(--spacing-xs) var(--spacing-sm)' }}>{t("تعديل")}</button>
                    <button className="btn btn-danger" onClick={() => handleDeleteGrant(grant.id, `${tool?.name || grant.tool_name} — ${employee?.name || grant.employee_id}`)} style={{ padding: 'var(--spacing-xs) var(--spacing-sm)' }}>{t("سحب المنح")}</button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* MCP Servers */}
      <div className="card" style={{ marginBottom: 'var(--spacing-lg)', padding: 'var(--spacing-lg)' }}>
        <div className="section-header">
          <h3>{t("خوادم MCP")}</h3>
          <button className="btn btn-primary" onClick={() => setShowMcpForm(true)}>
            {t("إضافة خادم")}
          </button>
        </div>

        {showMcpForm && (
          <div ref={mcpOverlayRef} className="modal-overlay" onClick={() => setShowMcpForm(false)} role="dialog" aria-modal="true" aria-label={t("إضافة خادم MCP")}>
            <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '500px' }}>
              <h3>{t("إضافة خادم MCP")}</h3>
              {mcpError && <div className="error-message small">{mcpError}</div>}
              <div className="form-group">
                <label htmlFor="mcp-name">{t("الاسم")}</label>
                <input
                  id="mcp-name"
                  type="text"
                  value={mcpName}
                  onChange={e => setMcpName(e.target.value)}
                  placeholder={t("اسم الخادم")}
                />
              </div>
              <div className="form-group">
                <label htmlFor="mcp-transport">{t("نوع النقل")}</label>
                <select
                  id="mcp-transport"
                  value={mcpTransport}
                  onChange={e => setMcpTransport(e.target.value as 'stdio' | 'http')}
                >
                  <option value="stdio">{t("stdio (سطر الأوامر)")}</option>
                  <option value="http">HTTP</option>
                </select>
              </div>
              {mcpTransport === 'stdio' && (
                <>
                  <div className="form-group">
                    <label htmlFor="mcp-command">{t("الأمر")}</label>
                    <input
                      id="mcp-command"
                      type="text"
                      value={mcpCommand}
                      onChange={e => setMcpCommand(e.target.value)}
                      placeholder={t("مثال: npx")}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="mcp-args">{t("المعاملات (مفصولة بفواصل)")}</label>
                    <input
                      id="mcp-args"
                      type="text"
                      value={mcpArgs}
                      onChange={e => setMcpArgs(e.target.value)}
                      placeholder={t("مثال: -y, @modelcontextprotocol/server-filesystem, /home/user/docs")}
                    />
                  </div>
                </>
              )}
              {mcpTransport === 'http' && (
                <div className="form-group">
                  <label htmlFor="mcp-url">{t("الرابط (URL)")}</label>
                  <input
                    id="mcp-url"
                    type="url"
                    value={mcpUrl}
                    onChange={e => setMcpUrl(e.target.value)}
                    placeholder="https://example.com/mcp"
                  />
                </div>
              )}
              <div className="modal-actions">
                <button className="btn btn-secondary" onClick={() => setShowMcpForm(false)}>{t("إلغاء")}</button>
                <button className="btn btn-primary" onClick={handleCreateMcpServer}>{t("إنشاء")}</button>
              </div>
            </div>
          </div>
        )}

        {mcpServers.length === 0 && !showMcpForm && (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>{t("لا توجد خوادم MCP")}</p>
        )}

        {mcpServers.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
            {mcpServers.map((server) => (
              <div key={server.id} className="mcp-server-card" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 'var(--spacing-sm)', padding: 'var(--spacing-md)', border: '1px solid var(--color-border)', borderRadius: 'var(--border-radius)', background: 'var(--color-bg-primary)' }}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-xs)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                    <strong>{server.name}</strong>
                    <span className={`status-badge ${server.enabled ? 'status-completed' : 'status-error'}`} style={{ fontSize: '0.82rem' }}>
                      {server.enabled ? t("مفعل") : t("معطل")}
                    </span>
                  </div>
                  <div style={{ fontSize: '0.875rem', color: 'var(--color-text-secondary)' }}>
                    {t("النقل:") + ' '}{server.transport}
                    {server.command && <span style={{ marginRight: 'var(--spacing-sm)' }}>{t("| الأمر:") + ' '}{server.command}</span>}
                    {server.args && <span style={{ marginRight: 'var(--spacing-sm)' }}>{t("| المعاملات:") + ' '}{server.args}</span>}
                    {server.url && <span style={{ marginRight: 'var(--spacing-sm)' }}>{t("| الرابط:") + ' '}{server.url}</span>}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 'var(--spacing-xs)' }}>
                  <button className="btn btn-secondary" onClick={() => handleDiscoverMcpServer(server.id)} style={{ padding: 'var(--spacing-xs) var(--spacing-sm)' }}>
                    {t("اكتشاف الأدوات")}
                  </button>
                  <button className="btn btn-danger" onClick={() => handleDeleteMcpServer(server.id)} style={{ padding: 'var(--spacing-xs) var(--spacing-sm)' }}>
                    {t("حذف")}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {discoveredTools && (
          <div ref={discoveredOverlayRef} className="modal-overlay" onClick={closeDiscoveredTools} style={{ zIndex: 200 }} role="dialog" aria-modal="true" aria-label={t("الأدوات المكتشفة من")}>
            <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '600px', maxHeight: '70vh', overflow: 'auto' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--spacing-md)' }}>
                <h3>{t("الأدوات المكتشفة من")}{discoveredTools.tools.length > 0 ? t("الخادم") : t("الخادم (لا توجد أدوات)")}</h3>
                <button className="btn btn-secondary" onClick={closeDiscoveredTools}>{t("إغلاق")}</button>
              </div>
              {discoveredTools.error && (
                <div className="error-message small" style={{ marginBottom: 'var(--spacing-md)' }}>{discoveredTools.error}</div>
              )}
              {discoveredTools.tools.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
                  {discoveredTools.tools.map((tool: any, idx: number) => (
                    <div key={idx} style={{ padding: 'var(--spacing-md)', border: '1px solid var(--color-border)', borderRadius: 'var(--border-radius)', background: 'var(--color-bg-primary)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--spacing-xs)' }}>
                        <strong>{tool.name}</strong>
                        <span className="status-badge" style={{ fontSize: '0.82rem' }}>{tool.source}</span>
                      </div>
                      <p style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem', marginBottom: 'var(--spacing-xs)' }}>{tDynamic(tool.description)}</p>
                      <details style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                        <summary>{t("المعاملات")}</summary>
                        <pre style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', marginTop: 'var(--spacing-xs)', background: 'var(--color-bg-secondary)', padding: 'var(--spacing-xs)', borderRadius: 'var(--border-radius)' }}>
                          {JSON.stringify(tool.parameters, null, 2)}
                        </pre>
                      </details>
                    </div>
                  ))}
                </div>
              ) : (
                <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>{t("لم يتم اكتشاف أي أدوات")}</p>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Execution Audit Log */}
      <div className="card" style={{ padding: 'var(--spacing-lg)' }}>
        <h3>{t("سجل تنفيذ الأدوات")}</h3>
        {executions.length === 0 && (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-lg)' }}>{t("لا توجد تنفيذات مسجلة")}</p>
        )}
        {executions.length > 0 && (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
              <thead>
                <tr style={{ textAlign: 'right', borderBottom: '2px solid var(--color-border)' }}>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الأداة")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الحالة")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("المدة (مللي ثانية)")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الوقت")}</th>
                  <th style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{t("الموظف")}</th>
                </tr>
              </thead>
              <tbody>
                {executions.map((exec) => {
                  const employee = employees.find(e => e.id === exec.employee_id)
                  return (
                    <tr key={exec.id} style={{ borderBottom: '1px solid var(--color-border)' }}>
                      <td style={{ padding: 'var(--spacing-sm)', fontFamily: 'monospace', fontSize: '0.8rem' }}>
                        {exec.tool_name}
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        <span className={`status-badge ${statusClass(exec.status)}`}>{statusLabel(exec.status)}</span>
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)', textAlign: 'right' }}>{exec.duration_ms}</td>
                      <td style={{ padding: 'var(--spacing-sm)', whiteSpace: 'nowrap' }}>
                        {formatDateTime(exec.created_at)}
                      </td>
                      <td style={{ padding: 'var(--spacing-sm)' }}>
                        {employee?.name || exec.employee_id}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}