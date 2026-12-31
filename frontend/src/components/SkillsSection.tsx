import { useEffect, useRef, useState } from 'react'
import { PasswordInput } from './PasswordInput'
import { friendlyError } from '../shared/errors'
import { notify } from './Toasts'
import { listEmployees } from '../api/employees'
import * as api from '../api/skills'
import { t, tDynamic } from '../i18n'

const VETTING_LABEL: Record<string, string> = { ok: "سليم", warning: "تحذير", blocked: "محظور" }
const SOURCE_LABEL: Record<string, string> = { builtin: "مدمجة", manual: "يدوية", folder: "مجلد", zip: "أرشيف ZIP", github: "GitHub" }

export function SkillsSection({ companyId }: { companyId: string }) {
  const [skills, setSkills] = useState<api.Skill[]>([])
  const [employees, setEmployees] = useState<any[]>([])
  const [empId, setEmpId] = useState('')
  const [assigned, setAssigned] = useState<api.EmployeeSkill[]>([])
  const [mcps, setMcps] = useState<api.McpServer[]>([])
  const [msg, setMsg] = useState('')
  const [form, setForm] = useState({ name: '', description: '', instructions: '' })
  const [imp, setImp] = useState('')
  const [mcpForm, setMcpForm] = useState({ name: '', transport: 'stdio', command: '', args: '', url: '', secret_value: '' })
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const seqRef = useRef(0)
  const empSeqRef = useRef(0)

  const load = async () => {
    const seq = ++seqRef.current
    const forCompany = companyId
    setLoading(true)
    // Settled, not all-or-nothing: employees failing must not hide
    // skills (and the reverse). Previous data stays on refetch error.
    const [s, e] = await Promise.allSettled([api.listSkills(forCompany), listEmployees(forCompany)])
    if (seqRef.current !== seq) return
    if (s.status === 'fulfilled') setSkills(s.value)
    if (e.status === 'fulfilled') {
      setEmployees(e.value)
      setEmpId(prev => (prev && e.value.some((x: any) => x.id === prev)) ? prev : (e.value[0]?.id ?? ''))
    }
    setLoadError(s.status === 'rejected' || e.status === 'rejected' ? t("تعذر تحميل المهارات") : '')
    setLoading(false)
  }
  useEffect(() => {
    // Company switch: the previous company's employee id is invalid
    // here; clear selection/assignments before loading the new ones.
    seqRef.current += 1
    empSeqRef.current += 1
    setEmpId(''); setAssigned([]); setMcps([]); setSkills([]); setEmployees([])
    load()
  }, [companyId])
  useEffect(() => {
    if (!empId) { setAssigned([]); setMcps([]); return }
    const seq = ++empSeqRef.current
    const forCompany = companyId
    const forEmployee = empId
    api.employeeSkills(forCompany, forEmployee)
      .then(rows => { if (empSeqRef.current === seq) setAssigned(rows) })
      .catch(() => { if (empSeqRef.current === seq) setLoadError(t("تعذر تحميل المهارات")) })
    api.listMcp(forCompany, forEmployee)
      .then(rows => { if (empSeqRef.current === seq) setMcps(rows) })
      .catch(() => { if (empSeqRef.current === seq) setLoadError(t("تعذر تحميل المهارات")) })
  }, [empId, companyId, skills])

  const assignedIds = new Set(assigned.map(a => a.skill_id))
  const act = async (fn: () => Promise<any>, ok: string, focusAfter?: string) => {
    try {
      await fn(); setMsg(ok); notify('success', ok); await load()
      // Deleting the focused card's button would drop focus to body;
      // land on the next delete button (or the create name field).
      if (focusAfter) requestAnimationFrame(() => {
        (document.querySelector<HTMLElement>(focusAfter)
          || document.querySelector<HTMLElement>('#skill-name'))?.focus()
      })
    } catch (err: any) { setMsg(friendlyError(err, t("فشل التنفيذ"))) }
  }

  return (
    <div className="skills-section">
      <div className="section-header"><h2>{t("المهارات وMCP لكل موظف")}</h2></div>
      <p>{t("كل موظف له مهاراته الخاصة وخوادم MCP المرتبطة به وحده. الأسرار تُحفظ مشفرة ولا تظهر أبدًا.")}</p>
      {msg && <div className="card" role="status" ref={el => { el?.scrollIntoView?.({ block: 'center' }) }} style={{ padding: '14px 18px', marginBottom: 16, overflowWrap: 'anywhere' }}>{msg}</div>}
      {loadError && (
        <div className="error-message error-state" role="alert">
          <span>{loadError}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>
        </div>
      )}
      {loading && skills.length === 0 && <p className="section-loading" role="status">{t("جاري التحميل...")}</p>}
      <div className="form-group">
        <label htmlFor="skills-employee">{t("الموظف")}</label>
        <select id="skills-employee" value={empId} onChange={e => setEmpId(e.target.value)}
          aria-describedby={employees.length === 0 ? 'skills-no-employees' : undefined}>
          {employees.map(e => <option key={e.id} value={e.id}>{e.name} — {e.role}</option>)}
        </select>
        {employees.length === 0 && !loading && (
          <p id="skills-no-employees" className="muted" role="status" style={{ margin: '6px 0 0' }}>
            {t("لا موظفين بعد — أضف أول موظف لترى حضور الفريق هنا.")}
          </p>
        )}
      </div>

      <h3>{t("مكتبة المهارات")}</h3>
      {!loading && !loadError && skills.length === 0 && <p className="empty-state">{t("لا مهارات في المكتبة بعد.")}</p>}
      <div style={{ display: 'grid', gap: 16 }}>
        {skills.map(s => {
          const a = assigned.find(x => x.skill_id === s.id)
          return (
            <div key={s.id} className="card" style={{ padding: 20, display: 'grid', gap: 10, minWidth: 0, overflowWrap: 'anywhere' }}>
              <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <strong>{s.display_name || s.name}</strong>
                <span className="badge">{t(SOURCE_LABEL[s.source] ?? s.source)}</span>
                <span className="badge">{t("فحص:")} {t(VETTING_LABEL[s.vetting_status] ?? s.vetting_status)}</span>
                <span className="badge">v{s.version}</span>
              </div>
              <div>{s.description}</div>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                {!a && <button className="btn btn-primary" disabled={!empId} onClick={() => act(() => api.assignSkill(empId, { company_id: companyId, skill_id: s.id }), t("تم تعيين المهارة"))}>{t("تعيين للموظف")}</button>}
                {a && <>
                  <button className="btn btn-secondary" onClick={() => act(() => api.toggleEmployeeSkill(companyId, empId, s.id, !a.enabled), a.enabled ? t("تم التعطيل") : t("تم التفعيل"))}>{a.enabled ? t("تعطيل") : t("تفعيل")}</button>
                  <button className="btn btn-danger" onClick={() => act(() => api.unassignSkill(companyId, empId, s.id), t("تم إلغاء التعيين"))}>{t("إلغاء التعيين")}</button>
                </>}
                {!s.is_builtin && <button className="btn btn-danger" data-skill-delete onClick={() => { if (window.confirm(`${t("حذف من المكتبة")}: ${s.display_name || s.name}\n${t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء.")}`)) act(() => api.deleteSkill(companyId, s.id), t("تم الحذف"), '[data-skill-delete]') }}>{t("حذف من المكتبة")}</button>}
              </div>
            </div>
          )
        })}
      </div>

      <h3>{t("مهارة جديدة")}</h3>
      <div className="form" style={{ display: 'grid', gap: 12 }}>
        <div className="form-group"><label htmlFor="skill-name">{t("الاسم")}</label><input id="skill-name" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
        <div className="form-group"><label htmlFor="skill-description">{t("الوصف")}</label><input id="skill-description" value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></div>
        <div className="form-group"><label htmlFor="skill-instructions">{t("التعليمات")}</label><textarea id="skill-instructions" rows={5} value={form.instructions} onChange={e => setForm({ ...form, instructions: e.target.value })} /></div>
        <button className="btn btn-primary" onClick={() => { if (!form.name.trim() || !form.instructions.trim()) { setMsg(t("أدخل اسم المهارة وتعليماتها")); document.getElementById(!form.name.trim() ? 'skill-name' : 'skill-instructions')?.focus(); return } act(() => api.createSkill({ company_id: companyId, ...form }), t("تم إنشاء المهارة")) }}>{t("إنشاء")}</button>
      </div>

      <h3>{t("استيراد مهارة")}</h3>
      <div className="form" style={{ display: 'grid', gap: 12 }}>
        <div className="form-group"><label htmlFor="skill-import">{t("محتوى SKILL.md أو رابط GitHub")}</label><textarea id="skill-import" rows={4} value={imp} onChange={e => setImp(e.target.value)} /></div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button className="btn btn-secondary" onClick={() => { if (!imp.trim()) { setMsg(t("لا يمكن ترك هذا الحقل فارغًا.")); document.getElementById('skill-import')?.focus(); return } act(() => api.importSkill({ company_id: companyId, kind: imp.trim().startsWith('http') ? 'github' : 'markdown', content: imp, url: imp.trim() }), t("تم الاستيراد بعد الفحص")) }}>{t("استيراد نص/رابط")}</button>
          <label className="btn btn-secondary">{t("استيراد ZIP")}
            <input type="file" accept=".zip" style={{ display: 'none' }} onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) act(() => api.importSkillZip(companyId, f), t("تم استيراد ZIP بعد الفحص")) }} />
          </label>
        </div>
      </div>

      <h3>{t("خوادم MCP المرتبطة بهذا الموظف")}</h3>
      <div style={{ display: 'grid', gap: 16 }}>
        {mcps.map(m => (
          <div key={m.id} className="card" style={{ padding: 20, display: 'grid', gap: 10, minWidth: 0, overflowWrap: 'anywhere' }}>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
              <strong>{m.name}</strong><span className="badge">{m.transport}</span>
              <span className="badge">{t("الحالة:")} {tDynamic(m.health_status)}</span>
              <span className="badge">{m.employee_id ? t("خاص بالموظف") : t("عام للشركة")}</span>
              {m.has_secret && <span className="badge">{t("سر محفوظ مشفر")}</span>}
            </div>
            <div dir="ltr" style={{ textAlign: 'left' }}>{m.command || m.url}</div>
            {m.discovered_tools && <div>{t("الأدوات المكتشفة:") + ' '}{(() => { try { return JSON.parse(m.discovered_tools).map((t: any) => t.name).join(t("،")) } catch { return '' } })()}</div>}
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <button className="btn btn-secondary" onClick={() => act(async () => { const r = await api.discoverMcp(companyId, m.id); if (r.error) throw new Error(r.error) }, t("تم اكتشاف الأدوات"))}>{t("اختبار واكتشاف الأدوات")}</button>
              <button className="btn btn-secondary" onClick={() => act(() => api.patchMcp(companyId, m.id, { enabled: !m.enabled }), m.enabled ? t("تم التعطيل") : t("تم التفعيل"))}>{m.enabled ? t("تعطيل") : t("تفعيل")}</button>
              <button className="btn btn-danger" data-mcp-delete onClick={() => { if (window.confirm(`${t("حذف")}: ${m.name}\n${t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء.")}`)) act(() => api.deleteMcp(companyId, m.id), t("تم الحذف"), '[data-mcp-delete]') }}>{t("حذف")}</button>
            </div>
          </div>
        ))}
        {!mcps.length && !loading && <p className="empty-state">{t("لا خوادم MCP مرتبطة بعد.")}</p>}
      </div>

      <h3>{t("ربط MCP جديد بهذا الموظف")}</h3>
      <div className="form" style={{ display: 'grid', gap: 12 }}>
        <div className="form-group"><label htmlFor="skill-mcp-name">{t("الاسم")}</label><input id="skill-mcp-name" value={mcpForm.name} onChange={e => setMcpForm({ ...mcpForm, name: e.target.value })} /></div>
        <div className="form-group"><label htmlFor="skill-mcp-transport">{t("النوع")}</label>
          <select id="skill-mcp-transport" value={mcpForm.transport} onChange={e => setMcpForm({ ...mcpForm, transport: e.target.value })}>
            <option value="stdio">{t("stdio (أمر محلي)")}</option><option value="http">HTTP</option>
          </select></div>
        {mcpForm.transport === 'stdio' ? <>
          <div className="form-group"><label htmlFor="skill-mcp-command">{t("الأمر")}</label><input id="skill-mcp-command" dir="ltr" value={mcpForm.command} onChange={e => setMcpForm({ ...mcpForm, command: e.target.value })} /></div>
          <div className="form-group"><label htmlFor="skill-mcp-args">{t("الوسائط (مفصولة بمسافات)")}</label><input id="skill-mcp-args" dir="ltr" value={mcpForm.args} onChange={e => setMcpForm({ ...mcpForm, args: e.target.value })} /></div>
        </> : <div className="form-group"><label htmlFor="skill-mcp-url">{t("الرابط")}</label><input id="skill-mcp-url" dir="ltr" value={mcpForm.url} onChange={e => setMcpForm({ ...mcpForm, url: e.target.value })} /></div>}
        <div className="form-group"><label htmlFor="skill-mcp-secret">{t("سر/مفتاح (اختياري، يُحفظ مشفرًا)")}</label><PasswordInput id="skill-mcp-secret" autoComplete="off" value={mcpForm.secret_value} onChange={e => setMcpForm({ ...mcpForm, secret_value: e.target.value })} /></div>
        <button className="btn btn-primary" disabled={!empId} onClick={() => {
          const missing = !mcpForm.name.trim() ? 'skill-mcp-name'
            : mcpForm.transport === 'stdio' && !mcpForm.command.trim() ? 'skill-mcp-command'
            : mcpForm.transport === 'http' && !mcpForm.url.trim() ? 'skill-mcp-url' : null
          if (missing) { setMsg(t("لا يمكن ترك هذا الحقل فارغًا.")); document.getElementById(missing)?.focus(); return }
          act(() => api.createMcp(companyId, { name: mcpForm.name, transport: mcpForm.transport, command: mcpForm.command || undefined, args: mcpForm.args ? mcpForm.args.split(/\s+/) : undefined, url: mcpForm.url || undefined, secret_value: mcpForm.secret_value || undefined, employee_id: empId }), t("تم ربط MCP بالموظف")) }}>{t("ربط بالموظف")}</button>
      </div>
    </div>
  )
}
