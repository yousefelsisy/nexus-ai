import { useEffect, useState } from 'react'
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
  const load = () => adminBoard(companyId).then(r => setItems(r.items)).catch((e:any)=>setMsg(friendlyError(e, t("فشل التنفيذ"))))
  useEffect(() => { load() }, [companyId])
  const act = async (it:any, decision:string) => {
    try { await adminAction({ company_id: it.company_id, kind: it.kind, item_id: it.id, decision, note: notes[it.id] || undefined }); setMsg(t("تم التنفيذ")); notify('success', t("تم التنفيذ")); load() }
    catch (e:any) { setMsg(friendlyError(e, t("فشل التنفيذ"))) }
  }
  return (
    <div>
      <h2>{t("لوحة الأدمن — محتاج ردك (")}{items.length})</h2>
      <p>{t("كل ما يحتاج قرارك من المدير التنفيذي والموظفين في مكان واحد: موافقات، اقتراحات، توظيف، ومهام متوقفة.")}</p>
      {msg && <div className="error-message" role="status">{msg}</div>}
      <div style={{ display:'grid', gap:16 }}>
        {items.map(it => (
          <div key={it.kind+it.id} className="card" style={{ padding:20, display:'grid', gap:12 }}>
            <div style={{ display:'flex', gap:12, flexWrap:'wrap', alignItems:'center' }}>
              <strong>{tDynamic(it.title)}</strong><span className="badge">{KIND[it.kind] ? t(KIND[it.kind]) : it.kind}</span>
              {it.from && <span className="badge">{t("من:")}{it.from}</span>}
              {it.company && <span className="badge">{it.company}</span>}
            </div>
            <div style={{ whiteSpace:'pre-wrap' }}>{tDynamic(it.detail)}</div>
            <div className="form-group"><label>{t("رد/ملحوظة")}</label>
              <input value={notes[it.id]||''} onChange={e=>setNotes({...notes,[it.id]:e.target.value})} /></div>
            <div style={{ display:'flex', gap:10, flexWrap:'wrap' }}>
              {it.actions.includes('approve') && <button className="btn btn-primary" onClick={()=>act(it,'approve')}>{t("اعتماد")}</button>}
              {it.actions.includes('reject') && <button className="btn btn-danger" onClick={()=>act(it,'reject')}>{t("رفض")}</button>}
              {it.actions.includes('forward') && <button className="btn btn-secondary" onClick={()=>act(it,'forward')}>{t("تصعيد")}</button>}
              {it.actions.includes('reply') && <button className="btn btn-primary" onClick={()=>act(it,'reply')}>{t("رد واستئناف المهمة")}</button>}
            </div>
          </div>
        ))}
        {!items.length && <EmptyState title={t("لا شيء يحتاج ردك الآن. 🎉")} hint={t("الموافقات والاقتراحات وطلبات التوظيف والمهام المتوقفة ستظهر هنا عندما تحتاج قرارك.")} />}
      </div>
    </div>
  )
}
