import { useCallback, useEffect, useRef, useState } from 'react'
import { t, tDynamic, formatDateTime } from '../i18n'
import { listEmployees, EmployeePublic } from '../api/employees'
import { friendlyError } from '../shared/errors'
import {
  Rec, asList, listMeetings, createMeeting, runMeeting, interveneMeeting,
  approveMeetingActions, listSchedules, createSchedule, updateSchedule,
  deleteSchedule, runScheduleNow, morningReport, getMarketplace,
  installSkillFromUrl, installEmployeeTemplate, getSkillsStore, SkillsStore, listVisualMemories,
  createVisualMemory, visualMemoryImageUrl, createRetailCodCompany,
  listNotifications, subscribeNotifications, testNotification,
  markNotificationRead, listSimulations, createSimulation,
} from '../api/features7'

type Tab = 'meetings' | 'workday' | 'marketplace' | 'visual' | 'template' | 'notifications' | 'simulations'

const TABS: { id: Tab; label: string }[] = [
  { id: 'meetings', label: "الاجتماعات" },
  { id: 'workday', label: "يوم العمل والتقرير الصباحي" },
  { id: 'marketplace', label: "السوق" },
  { id: 'visual', label: "الذاكرة البصرية" },
  { id: 'template', label: "قالب متجر دفع عند الاستلام" },
  { id: 'notifications', label: "الإشعارات" },
  { id: 'simulations', label: "المحاكاة" },
]

const s = (v: unknown): string => (v == null ? '' : typeof v === 'string' ? v : String(v))
const titleOf = (r: Rec) => s(r.title || r.name || r.subject || r.caption || r.id)
const errMsg = (e: unknown) => friendlyError(e, t("حدث خطأ"))

/** Render a backend text/list field (transcript, decisions, report...) readably. */
function FieldText({ value }: { value: unknown }) {
  if (value == null || value === '') return null
  if (typeof value === 'string') {
    const iso = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value)
    return <p style={{ whiteSpace: 'pre-wrap' }}>{iso ? formatDateTime(value) : value}</p>
  }
  if (Array.isArray(value)) {
    if (!value.length) return null
    return (
      <ul>
        {value.map((item, i) => (
          <li key={i} style={{ whiteSpace: 'pre-wrap' }}>
            {item && typeof item === 'object'
              ? (() => {
                  const r = item as Rec
                  const head = [s(r.speaker || r.employee_name || r.name),
                    s(r.text || r.content || r.message || r.title)].filter(Boolean).join(': ')
                  // Simulation results carry scores: show them, don't hide
                  // everything except the option name.
                  const lvl = (v: unknown) => tDynamic(s(v) === 'low' ? t("منخفضة")
                    : s(v) === 'medium' ? t("متوسطة") : s(v) === 'high' ? t("عالية") : s(v))
                  const score = r.score != null
                    ? ` — ${t("النتيجة")} ${s(r.score)}/100`
                      + (r.risk_level ? `${t("،")} ${lvl(r.risk_level)}` : '')
                    : ''
                  return (head + score) || JSON.stringify(item)
                })()
              : s(item)}
          </li>
        ))}
      </ul>
    )
  }
  if (typeof value === 'object') {
    const labels: Record<string, string> = {
      title: t("العنوان"), prompt: t("ماذا يفعل الموظفون؟"),
    }
    return <FieldText value={Object.entries(value as Rec)
      .map(([k, v]) => `${labels[k] ?? k}: ${s(v)}`)} />
  }
  return <p>{s(value)}</p>
}

function RecordBody({ r, fields }: { r: Rec; fields: [string, string][] }) {
  return (
    <>
      {fields.map(([key, label]) =>
        r[key] != null && r[key] !== '' && !(Array.isArray(r[key]) && !(r[key] as unknown[]).length) ? (
          <div key={key}><strong>{label}</strong><FieldText value={r[key]} /></div>
        ) : null,
      )}
    </>
  )
}

function StatusLine({ r }: { r: Rec }) {
  return (
    <p>
      {r.status ? <span>{t("الحالة")}: {tDynamic(s(r.status))} </span> : null}
      {r.created_at ? <span>· {formatDateTime(s(r.created_at))}</span> : null}
    </p>
  )
}

const row: React.CSSProperties = { display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'end' }
const grid: React.CSSProperties = { display: 'grid', gap: 20, gridTemplateColumns: 'repeat(auto-fill,minmax(min(280px,100%),1fr))', overflowWrap: 'anywhere' }

export function Features7Section({ companyId, onCompanyCreated }: {
  companyId: string
  onCompanyCreated?: (id: string) => void
}) {
  const [tab, setTab] = useState<Tab>('meetings')
  // Retry only makes sense for a failed load; action/validation
  // errors (e.g. no meeting participant) must not offer it —
  // reloading the tab does not fix the form (sweep 2026-12-30 16:54).
  const [error, setError] = useState<{ msg: string; retry: boolean } | null>(null)
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [loaded, setLoaded] = useState<Partial<Record<Tab, boolean>>>({})
  const seqRef = useRef(0)
  const storeSeqRef = useRef(0)
  const [employees, setEmployees] = useState<EmployeePublic[]>([])

  const [meetings, setMeetings] = useState<Rec[]>([])
  const [mTitle, setMTitle] = useState(''); const [mAgenda, setMAgenda] = useState('')
  const [mParts, setMParts] = useState<string[]>([])
  const [mPartQuery, setMPartQuery] = useState('')
  const [intervene, setIntervene] = useState<Record<string, string>>({})

  const [schedules, setSchedules] = useState<Rec[]>([])
  const [schTitle, setSchTitle] = useState(''); const [schPrompt, setSchPrompt] = useState('')
  const [schTime, setSchTime] = useState('09:00'); const [schEmployee, setSchEmployee] = useState('')
  const [report, setReport] = useState<Rec | null>(null)

  const [market, setMarket] = useState<Rec | null>(null)
  const [skillUrl, setSkillUrl] = useState('')
  const [store, setStore] = useState<SkillsStore | null>(null)
  const [storeQuery, setStoreQuery] = useState('')
  const [storeSort, setStoreSort] = useState('stars')
  const [storeBusy, setStoreBusy] = useState(false)
  const [storeError, setStoreError] = useState('')

  const [visuals, setVisuals] = useState<Rec[]>([])
  const [vTitle, setVTitle] = useState(''); const [vDesc, setVDesc] = useState('')
  const [vFile, setVFile] = useState<File | null>(null); const [vPreview, setVPreview] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)

  const [templateResult, setTemplateResult] = useState<Rec | null>(null)

  const [notifs, setNotifs] = useState<Rec[]>([])
  const [vapidKey, setVapidKey] = useState('')
  const [permission, setPermission] = useState<string>(
    typeof Notification !== 'undefined' ? Notification.permission : 'unsupported')

  const [sims, setSims] = useState<Rec[]>([])
  const [simTitle, setSimTitle] = useState(''); const [simScenario, setSimScenario] = useState('')
  const [simOptions, setSimOptions] = useState('')

  const act = useCallback(async (fn: () => Promise<void>, ok?: string) => {
    setBusy(true); setError(null); setNotice('')
    try { await fn(); if (ok) setNotice(ok) } catch (e) { setError({ msg: errMsg(e), retry: false }) }
    finally {
      setBusy(false)
      // Submit buttons disable while busy, which drops keyboard
      // focus to <body>; land on the notice/error or page heading.
      requestAnimationFrame(() => {
        if (document.activeElement !== document.body) return
        const target = document.querySelector<HTMLElement>('.features7-section [role="status"], .features7-section [role="alert"], .features7-section h2, h2')
        if (target) { target.tabIndex = -1; target.focus() }
      })
    }
  }, [])

  const loadStore = useCallback(async (q: string, sort: string, refresh: boolean) => {
    const seq = ++storeSeqRef.current
    setStoreBusy(true); setStoreError('')
    try {
      const rows = await getSkillsStore(companyId, q, sort, refresh)
      if (storeSeqRef.current === seq) setStore(rows)
    } catch (e) { if (storeSeqRef.current === seq) setStoreError(errMsg(e)) }
    finally { if (storeSeqRef.current === seq) setStoreBusy(false) }
  }, [companyId])

  const load = useCallback(async (which: Tab) => {
    const seq = ++seqRef.current
    const forCompany = companyId
    const current = () => seqRef.current === seq && forCompany === companyId
    try {
      // Guard before every setter: a slow previous-company response
      // must never overwrite the current company's lists.
      if (which === 'meetings') { const rows = await listMeetings(companyId); if (current()) setMeetings(rows) }
      else if (which === 'workday') { const rows = await listSchedules(companyId); if (current()) setSchedules(rows) }
      else if (which === 'marketplace') {
        const rows = await getMarketplace(companyId)
        if (current()) { setMarket(rows); void loadStore('', 'stars', false) }
      }
      else if (which === 'visual') { const rows = await listVisualMemories(companyId); if (current()) setVisuals(rows) }
      else if (which === 'notifications') {
        const { items, raw } = await listNotifications(companyId)
        if (current()) {
          setNotifs(items)
          setVapidKey(s(raw.vapid_public_key || raw.public_key || raw.vapidPublicKey))
        }
      } else if (which === 'simulations') { const rows = await listSimulations(companyId); if (current()) setSims(rows) }
      if (!current()) return
      setError(null)
      setLoaded(prev => ({ ...prev, [which]: true }))
    } catch (e) {
      if (seqRef.current !== seq) return
      // Keep previous tab data; mark loaded so the empty state does
      // not claim there is nothing, and offer retry in the banner.
      setError({ msg: errMsg(e), retry: true }); setLoaded(prev => ({ ...prev, [which]: true }))
    }
  }, [companyId, loadStore])

  useEffect(() => {
    seqRef.current += 1; storeSeqRef.current += 1
    setLoaded({}); setReport(null); setTemplateResult(null)
    setMeetings([]); setSchedules([]); setMarket(null); setStore(null)
    setVisuals([]); setNotifs([]); setSims([]); setEmployees([]); setError(null)
  }, [companyId])
  useEffect(() => { if (!loaded[tab] && tab !== 'template') void load(tab) }, [tab, loaded, load])
  useEffect(() => {
    let alive = true
    listEmployees(companyId)
      .then(rows => { if (alive) setEmployees(rows) })
      .catch(() => { /* keep previous employees on refetch error */ })
    return () => { alive = false }
  }, [companyId])
  useEffect(() => () => { if (vPreview) URL.revokeObjectURL(vPreview) }, [vPreview])

  const mergeMeeting = (updated: Rec) =>
    setMeetings(prev => prev.map(m => (s(m.id) === s(updated.id) ? { ...m, ...updated } : m)))

  const onPickImage = (f: File | null) => {
    // Sweep 2026-12-29 09:54: a non-image file (picked via
    // "all files") got a broken preview and only failed at save
    // with a raw backend message. Reject it here, in the UI language.
    if (f && !f.type.startsWith('image/')) {
      setVFile(null); setVPreview('')
      if (fileRef.current) fileRef.current.value = ''
      setError({ msg: t("اختر صورة أولًا"), retry: false })
      return
    }
    setError(null)
    setVFile(f)
    setVPreview(f ? URL.createObjectURL(f) : '')
  }

  const uploadVisual = () => act(async () => {
    if (!vFile) throw new Error(t("اختر صورة أولًا"))
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(s(reader.result)); reader.onerror = () => reject(reader.error)
      reader.readAsDataURL(vFile)
    })
    await createVisualMemory(companyId, {
      caption: [vTitle, vDesc].filter(Boolean).join(' — ') || vFile.name,
      image_data_url: dataUrl, file_name: vFile.name,
    })
    setVTitle(''); setVDesc(''); onPickImage(null)
    if (fileRef.current) fileRef.current.value = ''
    await load('visual')
  }, t("تم حفظ الذاكرة البصرية"))

  const enableNotifications = () => act(async () => {
    if (typeof Notification === 'undefined') throw new Error(t("المتصفح لا يدعم الإشعارات"))
    setPermission(await Notification.requestPermission())
  })

  const subscribePush = () => act(async () => {
    if (!('serviceWorker' in navigator) || !('PushManager' in window))
      throw new Error(t("المتصفح لا يدعم إشعارات الدفع"))
    if (typeof Notification !== 'undefined' && Notification.permission !== 'granted')
      setPermission(await Notification.requestPermission())
    const registration = await navigator.serviceWorker.ready
    const options: PushSubscriptionOptionsInit = { userVisibleOnly: true }
    if (vapidKey) {
      const padding = '='.repeat((4 - (vapidKey.length % 4)) % 4)
      const raw = atob((vapidKey + padding).replace(/-/g, '+').replace(/_/g, '/'))
      options.applicationServerKey = Uint8Array.from(raw, ch => ch.charCodeAt(0))
    }
    let subscription: PushSubscription
    try {
      subscription = await registration.pushManager.subscribe(options)
    } catch {
      throw new Error(t("تعذر الاشتراك في الدفع. قد يحتاج الخادم إلى مفتاح VAPID."))
    }
    const json = subscription.toJSON()
    if (!json.endpoint) throw new Error(t("تعذر الاشتراك في الدفع. قد يحتاج الخادم إلى مفتاح VAPID."))
    await subscribeNotifications(companyId, { endpoint: json.endpoint, keys: json.keys })
  }, t("تم الاشتراك في الإشعارات"))

  const skillTemplates = market ? asList(market, 'skill_sources', 'skills', 'skill_templates') : []
  const employeeTemplates = market
    ? asList(market, 'employee_templates', 'employees', 'templates') : []

  return (
    <div>
      <div className="section-header"><h2>{t("الاجتماعات والنمو")}</h2></div>
      <div role="tablist" aria-label={t("الاجتماعات والنمو")} style={{ ...row, marginBottom: 20 }}
        onKeyDown={e => {
          // Tablist pattern: arrows move between tabs (and select),
          // Home/End jump to the ends. Direction follows layout.
          const tabs = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]'))
          const idx = tabs.indexOf(document.activeElement as HTMLElement)
          if (idx === -1) return
          const rtl = document.documentElement.dir === 'rtl'
          let next: number | null = null
          if (e.key === 'ArrowRight') next = idx + (rtl ? -1 : 1)
          else if (e.key === 'ArrowLeft') next = idx + (rtl ? 1 : -1)
          else if (e.key === 'Home') next = 0
          else if (e.key === 'End') next = tabs.length - 1
          if (next === null) return
          e.preventDefault()
          const clamped = Math.max(0, Math.min(tabs.length - 1, next))
          tabs[clamped].focus()
          setTab(TABS[clamped].id)
        }}>
        {TABS.map(item => (
          <button key={item.id} role="tab" aria-selected={tab === item.id}
            className={`btn ${tab === item.id ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setTab(item.id)}>{t(item.label)}</button>
        ))}
      </div>
      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error.msg}</span>
          {error.retry && tab !== 'template' && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load(tab)}>{t("إعادة المحاولة")}</button>
          )}
        </div>
      )}
      {notice && <div className="card" role="status" style={{ marginBottom: 16 }}>{notice}</div>}
      {!loaded[tab] && tab !== 'template' && <div className="section-loading">{t("جاري التحميل...")}</div>}

      {tab === 'meetings' && loaded.meetings && (
        <div>
          <form className="card" style={{ marginBottom: 20 }} onSubmit={e => {
            e.preventDefault()
            // Validate here so a whitespace-only title focuses the
            // title field instead of sending a doomed request whose
            // generic error landed focus on the page heading
            // (real-use sweep 2026-12-31 07:54).
            if (!mTitle.trim()) {
              setError({ msg: t("املأ جميع الحقول المطلوبة"), retry: false })
              document.getElementById('f7-m-title')?.focus()
              return
            }
            if (!mParts.length) {
              setError({ msg: t("اختر مشاركًا واحدًا على الأقل"), retry: false })
              document.querySelector<HTMLElement>('.features7-section fieldset input[type="checkbox"]')?.focus()
              return
            }
            void act(async () => {
              await createMeeting(companyId, {
                title: mTitle, agenda: mAgenda, participant_ids: mParts,
              })
              setMTitle(''); setMAgenda(''); setMParts([]); setMPartQuery(''); await load('meetings')
            }, t("تم إنشاء الاجتماع"))
          }}>
            <h3>{t("اجتماع جديد")}</h3>
            <div className="form-group"><label htmlFor="f7-m-title">{t("العنوان")}</label>
              <input id="f7-m-title" required value={mTitle} onChange={e => setMTitle(e.target.value)} /></div>
            <div className="form-group"><label htmlFor="f7-m-agenda">{t("جدول الأعمال")}</label>
              <textarea id="f7-m-agenda" rows={3} value={mAgenda} onChange={e => setMAgenda(e.target.value)} /></div>
            <fieldset className="form-group" style={{ border: 'none', padding: 0, margin: 0 }}><legend>{t("المشاركون")}</legend>
              {employees.length === 0 && <p className="empty-state">{t("لا يوجد موظفون بعد")}</p>}
              {employees.length > 8 && (
                <input type="search" value={mPartQuery} aria-label={t("بحث")}
                  placeholder={t("بحث بالاسم أو الرمز...")}
                  onChange={e => setMPartQuery(e.target.value)}
                  style={{ marginBottom: 8 }} />
              )}
              {employees.length > 8 && mPartQuery.trim()
                && !employees.some(emp => mParts.includes(emp.id)
                  || emp.name.toLowerCase().includes(mPartQuery.trim().toLowerCase()))
                && <p className="empty-state">{t("لا نتائج")}</p>}
              {employees.filter(emp => !mPartQuery.trim() || mParts.includes(emp.id)
                || emp.name.toLowerCase().includes(mPartQuery.trim().toLowerCase())).map(emp => (
                <label key={emp.id}>
                  <input type="checkbox" checked={mParts.includes(emp.id)}
                    onChange={e => setMParts(prev => e.target.checked
                      ? [...prev, emp.id] : prev.filter(id => id !== emp.id))} /> {emp.name}
                </label>
              ))}
            </fieldset>
            <button className="btn btn-primary" disabled={busy}>{t("إنشاء الاجتماع")}</button>
          </form>
          {meetings.length === 0 && <p className="empty-state">{t("لا توجد اجتماعات بعد")}</p>}
          {/* Meeting results (minutes/action items) need a wide
              column; the shared 280px card grid squeezed them. */}
          <div style={{ ...grid, gridTemplateColumns: 'repeat(auto-fill,minmax(min(560px,100%),1fr))' }}>
            {meetings.map(m => (
              <article key={s(m.id)} className="card">
                <h3>{titleOf(m)}</h3><StatusLine r={m} />
                <RecordBody r={m} fields={[
                  ['agenda', t("جدول الأعمال")], ['transcript', t("المحضر")], ['messages', t("المحضر")],
                  ['minutes', t("المحضر")], ['summary', t("الملخص")], ['decisions', t("القرارات")],
                  ['action_items', t("بنود العمل")], ['actions', t("بنود العمل")],
                ]} />
                <div style={row}>
                  <button className="btn btn-primary" disabled={busy} onClick={() => void act(async () => {
                    mergeMeeting(await runMeeting(companyId, s(m.id))); await load('meetings')
                  }, t("انتهى الاجتماع"))}>{t("تشغيل الاجتماع")}</button>
                  <button className="btn btn-secondary" disabled={busy
                    || s(m.status) === 'draft' || s(m.status) === 'running'
                    || s(m.status) === 'actions_approved'
                    || !(Array.isArray(m.action_items) && m.action_items.length)
                      && !(Array.isArray(m.actions) && (m.actions as unknown[]).length)}
                    onClick={() => void act(async () => {
                    const res = await approveMeetingActions(companyId, s(m.id))
                    mergeMeeting((res.meeting as Rec) ?? res); await load('meetings')
                  }, t("تمت الموافقة على بنود العمل"))}>{t("الموافقة على بنود العمل")}</button>
                </div>
                <div className="form-group" style={{ marginTop: 12 }}>
                  <label htmlFor={`f7-intervene-${s(m.id)}`}>{t("تدخّل في الاجتماع")}</label>
                  <input id={`f7-intervene-${s(m.id)}`} value={intervene[s(m.id)] || ''}
                    onChange={e => setIntervene(prev => ({ ...prev, [s(m.id)]: e.target.value }))} />
                </div>
                <button className="btn btn-secondary" disabled={busy || !(intervene[s(m.id)] || '').trim()}
                  onClick={() => void act(async () => {
                    mergeMeeting(await interveneMeeting(companyId, s(m.id), intervene[s(m.id)]))
                    setIntervene(prev => ({ ...prev, [s(m.id)]: '' })); await load('meetings')
                  }, t("تم إرسال التدخل"))}>{t("إرسال التدخل")}</button>
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === 'workday' && loaded.workday && (
        <div>
          <form className="card" style={{ marginBottom: 20 }} onSubmit={e => {
            e.preventDefault()
            if (!schTitle.trim() || !schPrompt.trim()) {
              setError({ msg: t("لا يمكن ترك هذا الحقل فارغًا."), retry: false })
              document.getElementById(!schTitle.trim() ? 'f7-sch-title' : 'f7-sch-prompt')?.focus()
              return
            }
            void act(async () => {
              if (!schEmployee) throw new Error(t("اختر الموظف المسؤول"))
              await createSchedule(companyId, {
                name: schTitle.trim(), cron_or_time: schTime,
                task_template: { title: schTitle.trim(), prompt: schPrompt.trim() },
                employee_id: schEmployee, enabled: true,
              })
              setSchTitle(''); setSchPrompt(''); await load('workday')
            }, t("تم إنشاء الجدول"))
          }}>
            <h3>{t("جدول عمل جديد")}</h3>
            <div className="form-group"><label htmlFor="f7-sch-title">{t("العنوان")}</label>
              <input id="f7-sch-title" required value={schTitle} onChange={e => setSchTitle(e.target.value)} /></div>
            <div className="form-group"><label htmlFor="f7-sch-prompt">{t("ماذا يفعل الموظفون؟")}</label>
              <textarea id="f7-sch-prompt" rows={3} required value={schPrompt}
                onChange={e => setSchPrompt(e.target.value)} /></div>
            <div style={row}>
              <div className="form-group"><label htmlFor="f7-sch-time">{t("الوقت")}</label>
                <input id="f7-sch-time" type="time" value={schTime} onChange={e => setSchTime(e.target.value)} /></div>
              <div className="form-group"><label htmlFor="f7-sch-employee">{t("الموظف المسؤول")}</label>
                <select id="f7-sch-employee" required value={schEmployee}
                  onChange={e => setSchEmployee(e.target.value)}>
                  <option value="">{t("اختر الموظف المسؤول")}</option>
                  {employees.map(emp => <option key={emp.id} value={emp.id}>{emp.name}</option>)}
                </select></div>
            </div>
            <button className="btn btn-primary" disabled={busy} data-schedule-create>{t("إنشاء الجدول")}</button>
          </form>
          {schedules.length === 0 && <p className="empty-state">{t("لا توجد جداول بعد")}</p>}
          <div style={grid}>
            {schedules.map(sch => (
              <article key={s(sch.id)} className="card">
                <h3>{titleOf(sch)}</h3><StatusLine r={sch} />
                <RecordBody r={sch} fields={[
                  ['task_template', t("ماذا يفعل الموظفون؟")],
                  ['cron_or_time', t("الوقت")], ['last_run_at', t("آخر تشغيل")],
                ]} />
                <p>{sch.enabled === false ? t("معطّل") : t("مفعّل")}</p>
                <div style={row}>
                  <button className="btn btn-primary" disabled={busy} onClick={() => void act(async () => {
                    await runScheduleNow(companyId, s(sch.id)); await load('workday')
                  }, t("تم تشغيل الجدول"))}>{t("تشغيل الآن")}</button>
                  <button className="btn btn-secondary" disabled={busy} onClick={() => void act(async () => {
                    await updateSchedule(companyId, s(sch.id), { enabled: sch.enabled === false })
                    await load('workday')
                  })}>{sch.enabled === false ? t("تفعيل") : t("تعطيل")}</button>
                  <button className="btn btn-danger" disabled={busy} data-schedule-delete onClick={() => void (async () => {
                    await act(async () => {
                      await deleteSchedule(companyId, s(sch.id)); await load('workday')
                    }, t("تم حذف الجدول"))
                    // The deleted card held focus; land on the next
                    // delete button (or the create button), not body.
                    requestAnimationFrame(() => {
                      (document.querySelector<HTMLElement>('[data-schedule-delete]')
                        || document.querySelector<HTMLElement>('[data-schedule-create]'))?.focus()
                    })
                  })()}>{t("حذف")}</button>
                </div>
              </article>
            ))}
          </div>
          <div className="card" style={{ marginTop: 20 }}>
            <h3>{t("التقرير الصباحي")}</h3>
            <button className="btn btn-primary" disabled={busy} onClick={() => void act(async () => {
              setReport(await morningReport(companyId))
            })}>{t("عرض التقرير الصباحي")}</button>
            {report && (
              <div style={{ marginTop: 16 }}>
                <RecordBody r={report} fields={[
                  ['summary', t("الملخص")], ['report', t("التقرير الصباحي")], ['content', t("التقرير الصباحي")],
                  ['highlights', t("أهم النقاط")], ['pending_approvals', t("موافقات معلقة")],
                  ['cost_usd_24h', t("تكلفة آخر 24 ساعة (دولار)")], ['employees_active', t("موظفون نشطون")],
                  ['meetings', t("الاجتماعات")],
                ]} />
                {!report.summary && !report.report && !report.content &&
                  <FieldText value={Object.entries(report).map(([k, v]) => `${k}: ${s(v)}`)} />}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'marketplace' && loaded.marketplace && (
        <div>
          <section className="card" style={{ marginBottom: 24, display: 'grid', gap: 16 }}>
            <div style={{ display: 'grid', gap: 8 }}>
              <h3 style={{ margin: 0 }}>{t("متجر مهارات GitHub")}</h3>
              <p style={{ margin: 0 }}>{t("يفحص GitHub عن مهارات SKILL.md ويرتبها حسب النجوم. لا يحتاج إلى رمز، ولا يُثبّت شيئًا إلا بعد ضغطك وفحص الأمان.")}</p>
            </div>
            <form style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}
              onSubmit={e => { e.preventDefault(); void loadStore(storeQuery, storeSort, false) }}>
              <div className="form-group" style={{ flex: '1 1 260px', margin: 0 }}>
                <label htmlFor="f7-store-q">{t("ابحث في المهارات")}</label>
                <input id="f7-store-q" type="search" value={storeQuery}
                  onChange={e => setStoreQuery(e.target.value)}
                  placeholder={t("مثال: video, security, arabic")} />
              </div>
              <div className="form-group" style={{ margin: 0 }}>
                <label htmlFor="f7-store-sort">{t("الترتيب")}</label>
                <select id="f7-store-sort" value={storeSort}
                  onChange={e => { setStoreSort(e.target.value); void loadStore(storeQuery, e.target.value, false) }}>
                  <option value="stars">{t("الأعلى نجومًا")}</option>
                  <option value="updated">{t("الأحدث تحديثًا")}</option>
                  <option value="forks">{t("الأكثر نسخًا")}</option>
                </select>
              </div>
              <button className="btn btn-primary" disabled={storeBusy}>
                {storeBusy ? t("جاري الفحص...") : t("ابحث في GitHub")}
              </button>
              <button type="button" className="btn btn-secondary" disabled={storeBusy}
                onClick={() => void loadStore(storeQuery, storeSort, true)}>{t("تحديث")}</button>
            </form>
            {storeError && (
              <div className="error-message error-state" role="alert">
                <span>{storeError}</span>
                <button type="button" className="btn btn-secondary btn-sm" disabled={storeBusy}
                  onClick={() => void loadStore(storeQuery, storeSort, false)}>{t("إعادة المحاولة")}</button>
              </div>
            )}
            {store && (
              <p style={{ margin: 0 }}>
                {store.items.length} {t("مهارة من")} {store.repositories_scanned} {t("مستودعًا مفحوصًا")}
                {store.cached ? ` · ${t("نتائج محفوظة مؤقتًا")}` : ''}
                {store.stale ? ` · ${t("قد تكون قديمة بسبب حد GitHub")}` : ''}
              </p>
            )}
            {storeBusy && !store && <p className="empty-state">{t("جاري فحص GitHub...")}</p>}
            {store && store.items.length === 0 && !storeBusy && (
              <p className="empty-state">{t("لا توجد مهارات مطابقة. جرّب كلمة بحث أخرى.")}</p>
            )}
            <div style={grid}>
              {(store?.items ?? []).map(item => (
                <article key={item.id} className="card"
                  style={{ display: 'grid', gap: 12, alignContent: 'start' }}>
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                    <h4 style={{ margin: 0 }}>{item.name}</h4>
                    <span className="badge">★ {item.stars.toLocaleString()}</span>
                    <span className="badge">{item.license || t("لا ترخيص مكتشف")}</span>
                    <span className="badge">{t("فحص:")} {t(item.vetting_status === 'ok' ? "سليم" : item.vetting_status === 'warning' ? "تحذير" : item.vetting_status === 'blocked' ? "محظور" : "غير معروف")}</span>
                  </div>
                  <p style={{ margin: 0 }}>{item.description || t("لا وصف متاح")}</p>
                  <div dir="ltr" style={{ textAlign: 'left', display: 'grid', gap: 4, overflowWrap: 'anywhere' }}>
                    <span>{item.repo}</span>
                    <small>{item.skill_path}</small>
                  </div>
                  {item.vetting_findings.length > 0 && (
                    <small>{t("ملاحظات الفحص:")} {item.vetting_findings.join(', ')}</small>
                  )}
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                    <button className="btn btn-primary"
                      disabled={busy || item.installed || item.vetting_status === 'blocked'}
                      onClick={() => void act(async () => {
                        await installSkillFromUrl(companyId, item.skill_url)
                        await loadStore(storeQuery, storeSort, false)
                      }, t("تم تثبيت المهارة"))}>
                      {item.installed ? t("مثبتة") : t("تثبيت بعد الفحص")}
                    </button>
                    <a className="btn btn-secondary" href={item.skill_url}
                      target="_blank" rel="noreferrer">{t("عرض على GitHub")}</a>
                  </div>
                </article>
              ))}
            </div>
          </section>
          <form className="card" style={{ marginBottom: 20 }} onSubmit={e => {
            e.preventDefault()
            if (!skillUrl.trim()) {
              setError({ msg: t("لا يمكن ترك هذا الحقل فارغًا."), retry: false })
              document.getElementById('f7-skill-url')?.focus()
              return
            }
            void act(async () => {
              await installSkillFromUrl(companyId, skillUrl.trim()); setSkillUrl('')
              await load('marketplace')
            }, t("تم تثبيت المهارة"))
          }}>
            <h3>{t("تثبيت مهارة من رابط")}</h3>
            <p>{t("الصق رابط مهارة موثوقًا. راجع مصدرها قبل التثبيت، فالمهارات قد تنفّذ تعليمات داخل شركتك.")}</p>
            <div className="form-group"><label htmlFor="f7-skill-url">{t("رابط المهارة")}</label>
              <input id="f7-skill-url" type="url" dir="ltr" required value={skillUrl}
                onChange={e => setSkillUrl(e.target.value)} placeholder="https://…" /></div>
            <button className="btn btn-primary" disabled={busy}>{t("تثبيت المهارة")}</button>
          </form>
          <h3>{t("قوالب الموظفين")}</h3>
          {employeeTemplates.length === 0 && <p className="empty-state">{t("لا توجد قوالب موظفين متاحة")}</p>}
          <div style={grid}>
            {employeeTemplates.map(tpl => (
              <article key={s(tpl.id || tpl.template_id)} className="card">
                <h4>{titleOf(tpl)}</h4>
                <RecordBody r={tpl} fields={[['description', t("الوصف")], ['role', t("الدور")]]} />
                <button className="btn btn-primary" disabled={busy} onClick={() => void act(async () => {
                  await installEmployeeTemplate(companyId, s(tpl.template_id || tpl.id))
                }, t("تمت إضافة الموظف من القالب"))}>{t("إضافة هذا الموظف")}</button>
              </article>
            ))}
          </div>
          <h3 style={{ marginTop: 24 }}>{t("مهارات متاحة")}</h3>
          {skillTemplates.length === 0 && <p className="empty-state">{t("لا توجد مهارات متاحة في السوق")}</p>}
          <div style={grid}>
            {skillTemplates.map(sk => (
              <article key={s(sk.id || sk.url || sk.name)} className="card">
                <h4>{titleOf(sk)}</h4>
                <RecordBody r={sk} fields={[['description', t("الوصف")], ['url', t("رابط المهارة")]]} />
                {sk.url ? (
                  <button className="btn btn-secondary" disabled={busy} onClick={() => void act(async () => {
                    await installSkillFromUrl(companyId, s(sk.url)); await load('marketplace')
                  }, t("تم تثبيت المهارة"))}>{t("تثبيت المهارة")}</button>
                ) : null}
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === 'visual' && loaded.visual && (
        <div>
          <form className="card" style={{ marginBottom: 20 }} onSubmit={e => { e.preventDefault(); void uploadVisual() }}>
            <h3>{t("ذاكرة بصرية جديدة")}</h3>
            <div className="form-group"><label htmlFor="f7-v-title">{t("العنوان")}</label>
              <input id="f7-v-title" value={vTitle} onChange={e => setVTitle(e.target.value)} /></div>
            <div className="form-group"><label htmlFor="f7-v-desc">{t("الوصف")}</label>
              <textarea id="f7-v-desc" rows={2} value={vDesc} onChange={e => setVDesc(e.target.value)} /></div>
            <div className="form-group"><label htmlFor="f7-v-file">{t("الصورة")}</label>
              <input id="f7-v-file" ref={fileRef} type="file" accept="image/*" required
                onChange={e => onPickImage(e.target.files?.[0] ?? null)} /></div>
            {vPreview && <img src={vPreview} alt={t("معاينة الصورة")}
              style={{ maxWidth: 320, maxHeight: 240, borderRadius: 12, display: 'block', marginBottom: 12 }} />}
            {/* Save stays disabled until an image is picked; say why instead
                of leaving a silently dead button (sweep 2026-12-31 06:54). */}
            {!vFile && <p id="f7-v-hint" className="muted" style={{ margin: '0 0 12px' }}>{t("اختر صورة أولًا")}</p>}
            <button className="btn btn-primary" disabled={busy || !vFile}
              aria-describedby={!vFile ? 'f7-v-hint' : undefined}>{t("حفظ الذاكرة البصرية")}</button>
          </form>
          {visuals.length === 0 && <p className="empty-state">{t("لا توجد ذكريات بصرية بعد")}</p>}
          <div style={grid}>
            {visuals.map(v => (
              <article key={s(v.id)} className="card">
                <h3>{titleOf(v)}</h3><StatusLine r={v} />
                <VisualImage companyId={companyId} id={s(v.id)} alt={titleOf(v)} />
                <RecordBody r={v} fields={[['description', t("الوصف")], ['analysis', t("التحليل")], ['caption', t("الوصف")]]} />
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === 'template' && (
        <div className="card">
          <h3>{t("متجر دفع عند الاستلام جاهز")}</h3>
          <p>{t("ينشئ شركة جديدة مهيأة لمتجر بيع بالدفع عند الاستلام: موظفون وأقسام ومهام بداية لاستقبال الطلبات وتأكيدها ومتابعة الشحن. لن يغيّر شركتك الحالية.")}</p>
          <button className="btn btn-primary" disabled={busy} onClick={() => void act(async () => {
            setTemplateResult(await createRetailCodCompany())
          }, t("تم إنشاء شركة المتجر"))}>{t("إنشاء شركة المتجر")}</button>
          {templateResult && (
            <div style={{ marginTop: 16 }}>
              <p>{t("الشركة الجديدة")}: <strong>{titleOf((templateResult.company as Rec) ?? templateResult)}</strong></p>
              <RecordBody r={templateResult} fields={[['description', t("الوصف")], ['status', t("الحالة")]]} />
              {onCompanyCreated && (templateResult.company_id || templateResult.id) ? (
                <button className="btn btn-secondary"
                  onClick={() => onCompanyCreated(s(templateResult.company_id || templateResult.id))}>
                  {t("فتح الشركة الجديدة")}</button>
              ) : null}
            </div>
          )}
        </div>
      )}

      {tab === 'notifications' && loaded.notifications && (
        <div>
          <div className="card" style={{ marginBottom: 20 }}>
            <h3>{t("إشعارات المتصفح")}</h3>
            <p>{t("إذن الإشعارات")}: {permission === 'granted' ? t("ممنوح")
              : permission === 'denied' ? t("متوقف") : permission === 'unsupported'
                ? t("المتصفح لا يدعم الإشعارات") : t("لم يُطلب بعد")}</p>
            {/* Once denied, requestPermission() returns 'denied' without
                prompting, so Enable can never work again from here; say
                where to unblock instead (sweep 2026-12-31 06:54). */}
            {permission === 'denied' && (
              <p className="muted">{t("الإشعارات محظورة من إعدادات المتصفح. اسمح بها من إعدادات الموقع في المتصفح ثم حدّث الصفحة.")}</p>
            )}
            <div style={row}>
              <button className="btn btn-secondary" disabled={busy || permission === 'granted' || permission === 'denied'}
                onClick={() => void enableNotifications()}>{t("تفعيل إشعارات المتصفح")}</button>
              <button className="btn btn-secondary" disabled={busy}
                onClick={() => void subscribePush()}>{t("الاشتراك في إشعارات الدفع")}</button>
              <button className="btn btn-primary" disabled={busy} onClick={() => void act(async () => {
                await testNotification(companyId); await load('notifications')
              }, t("تم إرسال إشعار تجريبي"))}>{t("إرسال إشعار تجريبي")}</button>
              <button className="btn btn-ghost" disabled={busy}
                onClick={() => void load('notifications')}>{t("تحديث القائمة")}</button>
            </div>
          </div>
          {notifs.length === 0 && <p className="empty-state">{t("لا توجد إشعارات بعد")}</p>}
          <div style={grid}>
            {notifs.map(n => (
              <article key={s(n.id)} className="card">
                <h3>{titleOf(n)}</h3><StatusLine r={n} />
                <RecordBody r={n} fields={[['body', t("النص")], ['message', t("النص")], ['description', t("الوصف")]]} />
                {!(n.read_at || n.is_read || n.read) && (
                  <button className="btn btn-secondary" disabled={busy} onClick={() => void act(async () => {
                    await markNotificationRead(companyId, s(n.id)); await load('notifications')
                  }, t("تم وضع علامة مقروء"))}>{t("وضع علامة مقروء")}</button>
                )}
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === 'simulations' && loaded.simulations && (
        <div>
          <form className="card" style={{ marginBottom: 20 }} onSubmit={e => {
            e.preventDefault()
            const options = simOptions.split('\n').map(o => o.trim()).filter(Boolean)
            const emptySimField = !simTitle.trim() ? 'f7-sim-title'
              : !simScenario.trim() ? 'f7-sim-scenario'
              : !options.length ? 'f7-sim-options' : null
            if (emptySimField) {
              setError({
                msg: emptySimField === 'f7-sim-options'
                  ? t("اكتب خيارًا واحدًا على الأقل")
                  : t("املأ جميع الحقول المطلوبة"),
                retry: false,
              })
              document.getElementById(emptySimField)?.focus()
              return
            }
            void act(async () => {
              await createSimulation(companyId, {
                title: simTitle, scenario: simScenario,
                options: options.map(name => ({ name })),
              })
              setSimTitle(''); setSimScenario(''); setSimOptions(''); await load('simulations')
            }, t("تم إنشاء المحاكاة"))
          }}>
            <h3>{t("محاكاة جديدة")}</h3>
            <p>{t("جرّب سيناريو افتراضيًا قبل تنفيذه فعليًا. المحاكاة لا تنفّذ إجراءات حقيقية.")}</p>
            <div className="form-group"><label htmlFor="f7-sim-title">{t("العنوان")}</label>
              <input id="f7-sim-title" required value={simTitle} onChange={e => setSimTitle(e.target.value)} /></div>
            <div className="form-group"><label htmlFor="f7-sim-scenario">{t("السيناريو")}</label>
              <textarea id="f7-sim-scenario" rows={4} required value={simScenario}
                onChange={e => setSimScenario(e.target.value)} /></div>
            <div className="form-group"><label htmlFor="f7-sim-options">{t("الخيارات (خيار في كل سطر)")}</label>
              <textarea id="f7-sim-options" rows={3} required value={simOptions}
                onChange={e => setSimOptions(e.target.value)} /></div>
            <button className="btn btn-primary" disabled={busy}>{t("بدء المحاكاة")}</button>
          </form>
          {sims.length === 0 && <p className="empty-state">{t("لا توجد محاكاة بعد")}</p>}
          <div style={grid}>
            {sims.map(sim => (
              <article key={s(sim.id)} className="card">
                <h3>{titleOf(sim)}</h3><StatusLine r={sim} />
                <RecordBody r={sim} fields={[
                  ['scenario', t("السيناريو")], ['options', t("الخيارات")],
                  ['results', t("النتيجة")], ['recommendation', t("التوصية")],
                ]} />
              </article>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function VisualImage({ companyId, id, alt }: { companyId: string; id: string; alt: string }) {
  const [src, setSrc] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let url = ''; let cancelled = false
    visualMemoryImageUrl(companyId, id)
      .then(u => { url = u; if (!cancelled) setSrc(u) })
      .catch(() => { if (!cancelled) setFailed(true) })
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url) }
  }, [companyId, id])
  if (failed) return <p className="empty-state">{t("تعذر تحميل الصورة")}</p>
  if (!src) return <p>{t("جاري التحميل...")}</p>
  return <img src={src} alt={alt} style={{ maxWidth: '100%', maxHeight: 240, borderRadius: 12 }} />
}
