import { useEffect, useRef, useState } from 'react'
import { friendlyError } from '../shared/errors'
import { notify } from './Toasts'
import { adminBoard, adminAction } from '../api/skills'
import {t, tDynamic } from '../i18n'
import { EmptyState } from './uiStates'
const KIND: Record<string,string> = { approval:"موافقة", proposal:"اقتراح", hiring:"توظيف", task_blocked:"مهمة متوقفة" }
export function AdminBoardSection({ companyId }: { companyId: string }) {
  const [items, setItems] = useState<any[]>([])
  const [msg, setMsg] = useState('')
  const [notes, setNotes] = useState<Record<string,string>>({})
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const seqRef = useRef(0)
  const load = () => {
    const seq = ++seqRef.current
    const forCompany = companyId
    setLoading(true)
    adminBoard(forCompany)
      .then(r => { if (seqRef.current === seq) { setItems(r.items); setLoadError('') } })
      .catch((e:any) => { if (seqRef.current === seq) setLoadError(friendlyError(e, t("فشل التنفيذ"))) })
      .finally(() => { if (seqRef.current === seq) setLoading(false) })
  }
  useEffect(() => {
    seqRef.current += 1
    setItems([]); setNotes({}); setLoadError('')
    load()
  }, [companyId])
  const act = async (it:any, decision:string) => {
    if (busyId) return
    setBusyId(it.kind + it.id)
    try { await adminAction({ company_id: it.company_id, kind: it.kind, item_id: it.id, decision, note: notes[it.id] || undefined }); setMsg(t("تم التنفيذ")); notify('success', t("تم التنفيذ")); load() }
    catch (e:any) { setMsg(friendlyError(e, t("فشل التنفيذ"))) }
    finally { setBusyId(null) }
  }
  const kindCounts = Object.keys(KIND)
    .map(kind => ({ kind, count: items.filter(it => it.kind === kind).length }))
    .filter(x => x.count > 0)
  return (
    <div className="admin-board">
      <header className="admin-board-header">
        <div className="admin-board-heading">
          <h2>{t("لوحة الأدمن — محتاج ردك (")}{items.length})</h2>
          <p>{t("كل ما يحتاج قرارك من المدير التنفيذي والموظفين في مكان واحد: موافقات، اقتراحات، توظيف، ومهام متوقفة.")}</p>
        </div>
        {kindCounts.length > 0 && (
          <ul className="admin-board-summary" aria-label={t("لوحة الأدمن — محتاج ردك (")}>
            {kindCounts.map(({ kind, count }) => (
              <li key={kind} className="admin-board-summary-chip">
                <strong>{count}</strong>
                <span>{t(KIND[kind])}</span>
              </li>
            ))}
          </ul>
        )}
      </header>
      {msg && <div className="card" role="status" style={{ padding: '14px 18px', marginBottom: 16 }}>{msg}</div>}
      {loadError && (
        <div className="error-message error-state" role="alert">
          <span>{loadError}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>{t("إعادة المحاولة")}</button>
        </div>
      )}
      {loading && items.length === 0 && <p className="section-loading" role="status">{t("جاري التحميل...")}</p>}
      <div className="admin-board-grid">
        {items.map(it => (
          <article key={it.kind+it.id} className="card admin-board-card">
            <div className="admin-board-card-head">
              <strong>{tDynamic(it.title)}</strong>
              <span className="badge">{KIND[it.kind] ? t(KIND[it.kind]) : it.kind}</span>
              {it.from && <span className="badge">{t("من:") + ' '}{it.from}</span>}
              {it.company && <span className="badge">{it.company}</span>}
            </div>
            <div className="admin-board-detail">{tDynamic(it.detail)}</div>
            <div className="form-group admin-board-note">
              <label htmlFor={`admin-note-${it.kind}-${it.id}`}>{t("رد/ملحوظة")}</label>
              <textarea id={`admin-note-${it.kind}-${it.id}`} rows={3}
                value={notes[it.id]||''}
                onChange={e=>setNotes(prev=>({...prev,[it.id]:e.target.value}))} />
            </div>
            <div className="admin-board-actions">
              {it.actions.includes('approve') && <button className="btn btn-primary" disabled={busyId === it.kind + it.id} onClick={()=>act(it,'approve')}>{t("اعتماد")}</button>}
              {it.actions.includes('reject') && <button className="btn btn-danger" disabled={busyId === it.kind + it.id} onClick={()=>act(it,'reject')}>{t("رفض")}</button>}
              {it.actions.includes('forward') && <button className="btn btn-secondary" disabled={busyId === it.kind + it.id} onClick={()=>act(it,'forward')}>{t("تصعيد")}</button>}
              {it.actions.includes('reply') && <button className="btn btn-primary" disabled={busyId === it.kind + it.id} onClick={()=>act(it,'reply')}>{t("رد واستئناف المهمة")}</button>}
            </div>
          </article>
        ))}
      </div>
      {!items.length && !loading && !loadError && (
        <div className="admin-board-empty">
          <EmptyState title={t("لا شيء يحتاج ردك الآن. 🎉")} hint={t("الموافقات والاقتراحات وطلبات التوظيف والمهام المتوقفة ستظهر هنا عندما تحتاج قرارك.")} />
        </div>
      )}
    </div>
  )
}
