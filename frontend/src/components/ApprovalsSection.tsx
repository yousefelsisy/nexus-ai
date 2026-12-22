import { useEffect, useState } from 'react'
import { notify } from './Toasts'
import { listApprovals, approveRequest, rejectRequest, ApprovalRequest } from '../api/approvals'
import {t, tDynamic } from '../i18n'
import { EmptyState } from './uiStates'

export function ApprovalsSection({ companyId }: { companyId: string }) {
  const [items, setItems] = useState<ApprovalRequest[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const load = async () => {
    try { setItems(await listApprovals(companyId)) }
    catch { setError(t("تعذر تحميل طلبات الموافقة")) }
  }
  useEffect(() => { load() }, [companyId])

  const act = async (id: string, kind: 'approve' | 'reject') => {
    setBusy(id)
    try {
      if (kind === 'approve') await approveRequest(companyId, id)
      else await rejectRequest(companyId, id, t("مرفوض من الواجهة"))
      await load()
      notify('success', t("تم تنفيذ القرار"))
    } catch { setError(t("تعذر تنفيذ الإجراء")) }
    finally { setBusy(null) }
  }

  return (
    <div>
      <h2>{t("طلبات الموافقة")}</h2>
      {error && <div className="error-message">{error}</div>}
      {items.length === 0 && !error && <EmptyState title={t("لا توجد طلبات موافقة معلّقة.")} hint={t("عندما يطلب موظف موافقتك على مهمة أو ميزانية، سيظهر الطلب هنا لتقرر.")} />}
      <div className="approvals-list">
        {items.map((a) => (
          <div key={a.id} className="card">
            <div style={{ marginBottom: 8 }}>
              <strong>{a.approval_type === 'budget' ? t("موافقة ميزانية") : t("موافقة يدوية")}</strong>
            </div>
            {a.reason && <p style={{ marginBottom: 12 }}>{tDynamic(a.reason)}</p>}
            <div style={{ display: 'flex', gap: 12 }}>
              <button className="btn" disabled={busy === a.id} onClick={() => act(a.id, 'approve')}>{t("موافقة وتشغيل")}</button>
              <button className="btn btn-secondary" disabled={busy === a.id} onClick={() => act(a.id, 'reject')}>{t("رفض")}</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
