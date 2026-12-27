import { useCallback, useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import { friendlyError } from '../shared/errors'
import { notify } from './Toasts'
import {
  LocalBackup, UpdateCheck, backupBeforeUpdate, checkForUpdate, exportBackup, importBackup,
  listLocalBackups, restoreLocalBackup,
} from '../api/updates'

const fmtMB = (n?: number) => n ? `${Math.round(n / 1048576)} MB` : ''

export function UpdatesSection() {
  const [info, setInfo] = useState<UpdateCheck | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [backupPath, setBackupPath] = useState('')
  const [imported, setImported] = useState(false)
  const [localBackups, setLocalBackups] = useState<LocalBackup[]>([])
  const fileRef = useRef<HTMLInputElement>(null)

  const check = useCallback(async () => {
    setBusy('check')
    try { setInfo(await checkForUpdate()); setError(null) }
    catch (e) {
      // Update checks are admin-only on the backend; a non-admin opening
      // this page must not be greeted with a red error banner.
      if ((e as { status?: number })?.status === 403) setError(null)
      else setError(friendlyError(e, t("تعذر التحقق من التحديثات")))
    }
    finally { setBusy('') }
  }, [])

  useEffect(() => { check() }, [check])

  useEffect(() => {
    // Local backups (with the encrypted secret store) restore from
    // this list; upload Import refuses secret-carrying files.
    listLocalBackups().then(setLocalBackups).catch(() => { /* keep previous list */ })
  }, [backupPath])

  const doRestoreLocal = async (name: string) => {
    if (!window.confirm(t("استيراد هذه النسخة سيستبدل بياناتك الحالية بعد إعادة التشغيل. سيتم حفظ نسخة احتياطية من بياناتك الحالية أولًا. متابعة؟"))) return
    setBusy('import')
    try {
      await restoreLocalBackup(name)
      setImported(true)
      notify('success', t("تم الاستيراد، أعد تشغيل البرنامج"))
    } catch (e) { setError(friendlyError(e, t("فشل الاستيراد"))) }
    finally { setBusy('') }
  }

  const backup = async () => {
    setBusy('backup')
    try {
      const r = await backupBeforeUpdate()
      setBackupPath(r.path)
      notify('success', t("تم إنشاء النسخة الاحتياطية"))
    } catch (e) { setError(friendlyError(e, t("فشل إنشاء النسخة الاحتياطية"))) }
    finally { setBusy('') }
  }

  const doExport = async () => {
    setBusy('export')
    try { await exportBackup(); notify('success', t("تم تصدير النسخة الاحتياطية")) }
    catch (e) { setError(friendlyError(e, t("فشل التصدير"))) }
    finally { setBusy('') }
  }

  const doImport = async (file: File) => {
    if (!window.confirm(t("استيراد هذه النسخة سيستبدل بياناتك الحالية بعد إعادة التشغيل. سيتم حفظ نسخة احتياطية من بياناتك الحالية أولًا. متابعة؟"))) return
    setBusy('import')
    try {
      await importBackup(file)
      setImported(true)
      notify('success', t("تم الاستيراد، أعد تشغيل البرنامج"))
    } catch (e) { setError(friendlyError(e, t("فشل الاستيراد"))) }
    finally { setBusy('') }
  }

  const download = (url?: string) => { if (url) window.open(url, '_blank', 'noopener') }

  return (
    <div className="updates-section" style={{ display: 'grid', gap: 24 }}>
      <div className="section-header"><h2>{t("التحديثات والنسخ الاحتياطي")}</h2></div>
      {error && <div className="error-message" role="alert">{error}</div>}
      {imported && <div className="card" role="status" style={{ padding: 20 }}>
        {t("تم الاستيراد بنجاح. أغلق البرنامج وافتحه من جديد لتطبيق البيانات المستوردة.")}
      </div>}

      <div className="card" style={{ padding: 24, display: 'grid', gap: 16 }}>
        <h3>{t("تحديث البرنامج")}</h3>
        <p className="muted">
          {t("الإصدار الحالي")}: <strong>{info?.current_version || '…'}</strong>
          {info?.latest_version && <> · {t("أحدث إصدار")}: <strong>{info.latest_version}</strong></>}
        </p>
        {info && !info.update_available && (
          <p role="status">{t("أنت على أحدث إصدار. لا يوجد تحديث جديد.")}</p>
        )}
        {info?.update_available && (
          <>
            <p role="status"><strong>{t("يوجد تحديث جديد متاح!")}</strong></p>
            <ol style={{ display: 'grid', gap: 12, paddingInlineStart: 22, margin: 0 }}>
              <li>{t("اضغط زر لقطة ما قبل التحديث أولًا، وستُحفظ نسخة على هذا الجهاز فقط لتعود إليها لو فشل التحديث.")}</li>
              <li>{t("بعد نجاح النسخة الاحتياطية، نزّل نسخة نظامك: ويندوز ملف exe، لينكس ملف deb للتثبيت أو AppImage للتشغيل المباشر.")}</li>
              <li>{t("أغلق البرنامج، ثم ثبّت النسخة الجديدة فوق القديمة. بياناتك تبقى كما هي.")}</li>
              <li>{t("افتح البرنامج من جديد وتأكد أن شركاتك ومشاريعك موجودة. لو حدثت مشكلة، استورد النسخة الاحتياطية من زر الاستيراد بالأسفل.")}</li>
            </ol>
            {backupPath && <p className="muted" role="status">{t("تم إنشاء النسخة الاحتياطية")}: {backupPath}</p>}
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <button className="btn btn-primary" disabled={busy === 'backup'} onClick={backup}>
                {t("1. حفظ لقطة على هذا الجهاز قبل التحديث")}
              </button>
              <button className="btn btn-secondary" disabled={!backupPath || !info.windows}
                onClick={() => download(info.windows?.url)}>
                {t("2. تنزيل ويندوز")} {fmtMB(info.windows?.size_bytes)}
              </button>
              <button className="btn btn-secondary" disabled={!backupPath || !info.linux_deb}
                onClick={() => download(info.linux_deb?.url)}>
                {t("2. تنزيل لينكس deb")} {fmtMB(info.linux_deb?.size_bytes)}
              </button>
              <button className="btn btn-secondary" disabled={!backupPath || !info.linux_appimage}
                onClick={() => download(info.linux_appimage?.url)}>
                {t("2. تنزيل لينكس AppImage")} {fmtMB(info.linux_appimage?.size_bytes)}
              </button>
            </div>
            {!backupPath && <p className="muted">{t("أزرار التنزيل مقفولة حتى تنجح النسخة الاحتياطية.")}</p>}
          </>
        )}
        <div>
          <button className="btn btn-secondary" disabled={busy === 'check'} onClick={check}>
            {t("التحقق من التحديثات الآن")}
          </button>
        </div>
      </div>

      <div className="card" style={{ padding: 24, display: 'grid', gap: 16 }}>
        <h3>{t("ملف النسخة الاحتياطية: تنزيل واستعادة")}</h3>
        <p className="muted">
          {t("هذا هو ملف النسخة الاحتياطية الوحيد الذي تنقله بين الأجهزة: قاعدة البيانات والمشاريع والملفات في ملف zip واحد. لا يحتوي أبدًا على مفاتيح API أو كلمات المرور، فستحتاج إعادة إدخال مفاتيح المزودين بعد الاستعادة على جهاز جديد.")}
        </p>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <button className="btn btn-primary" disabled={busy === 'export'} onClick={doExport}>
            {t("تنزيل ملف النسخة الاحتياطية")}
          </button>
          <button className="btn btn-secondary" disabled={busy === 'import'}
            onClick={() => fileRef.current?.click()}>
            {t("استعادة من ملف")}
          </button>
          <input ref={fileRef} type="file" accept=".zip,application/zip" hidden
            aria-label={t("استعادة من ملف")}
            onChange={e => { const f = e.target.files?.[0]; if (f) doImport(f); e.target.value = '' }} />
        </div>
        <p className="muted">{t("عند الاستيراد يتم فحص الملف وحفظ نسخة من بياناتك الحالية أولًا، ثم تُطبق البيانات بعد إعادة تشغيل البرنامج.")}</p>
        {localBackups.length > 0 && (
          <div style={{ display: 'grid', gap: 12 }}>
            {localBackups.map(b => (
              <div key={b.name} style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <span className="muted">{b.name} {fmtMB(b.size_bytes)}</span>
                <button className="btn btn-secondary" disabled={busy === 'import'}
                  onClick={() => doRestoreLocal(b.name)}>
                  {t("استعادة هذه النسخة")}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
