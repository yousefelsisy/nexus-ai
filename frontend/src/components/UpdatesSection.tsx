import { useCallback, useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import { friendlyError } from '../shared/errors'
import { notify } from './Toasts'
import {
  LocalBackup, UpdateCheck, backupBeforeUpdate, checkForUpdate, exportBackup, importBackup,
  listLocalBackups, restoreLocalBackup,
} from '../api/updates'

const fmtMB = (n?: number) => n ? `${Math.round(n / 1048576)} MB` : ''

// Numeric semver compare: a local build can be AHEAD of the latest
// published release (e.g. 0.11.3 local vs 0.11.2 published), and
// "You are on the latest version" is then simply wrong.
export function isNewerVersion(a?: string | null, b?: string | null): boolean {
  if (!a || !b) return false
  const pa = a.split('.').map(n => parseInt(n, 10) || 0)
  const pb = b.split('.').map(n => parseInt(n, 10) || 0)
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0)
  }
  return false
}

export function UpdatesSection() {
  const [info, setInfo] = useState<UpdateCheck | null>(null)
  const [checkUnavailable, setCheckUnavailable] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [backupPath, setBackupPath] = useState('')
  const [imported, setImported] = useState(false)
  const [localBackups, setLocalBackups] = useState<LocalBackup[]>([])
  const fileRef = useRef<HTMLInputElement>(null)

  const check = useCallback(async () => {
    setBusy('check')
    try { setInfo(await checkForUpdate()); setError(null); setCheckUnavailable(false) }
    catch (e) {
      // Update checks are admin-only on the backend; a non-admin opening
      // this page must not be greeted with a red error banner — but
      // "Current version: …" forever is not an answer either.
      if ((e as { status?: number })?.status === 403) { setError(null); setCheckUnavailable(true) }
      else {
        setError(friendlyError(e, t("تعذر التحقق من التحديثات")))
        // A failed re-check must not keep claiming "latest version"
        // from the previous successful check.
        setInfo(prev => prev ? { ...prev, checked: false, update_available: false } : prev)
      }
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
      setError(null)
      setImported(true)
      notify('success', t("تم الاستيراد، أعد تشغيل البرنامج"))
    } catch (e) { setImported(false); setError(friendlyError(e, t("فشل الاستيراد"))) }
    finally { setBusy('') }
  }

  const backup = async () => {
    setBusy('backup')
    try {
      const r = await backupBeforeUpdate()
      setError(null)
      setBackupPath(r.path)
      notify('success', t("تم إنشاء النسخة الاحتياطية"))
    } catch (e) { setImported(false); setError(friendlyError(e, t("فشل إنشاء النسخة الاحتياطية"))) }
    finally { setBusy('') }
  }

  const doExport = async () => {
    setBusy('export')
    try { await exportBackup(); setError(null); notify('success', t("تم تصدير النسخة الاحتياطية")) }
    catch (e) { setImported(false); setError(friendlyError(e, t("فشل التصدير"))) }
    finally {
      setBusy('')
      // Mega hunt cycle 7: busy-disabled button dropped focus to BODY.
      requestAnimationFrame(() => document.getElementById('updates-export-btn')?.focus())
    }
  }

  const doImport = async (file: File) => {
    if (!window.confirm(t("استيراد هذه النسخة سيستبدل بياناتك الحالية بعد إعادة التشغيل. سيتم حفظ نسخة احتياطية من بياناتك الحالية أولًا. متابعة؟"))) return
    setBusy('import')
    try {
      await importBackup(file)
      setError(null)
      setImported(true)
      notify('success', t("تم الاستيراد، أعد تشغيل البرنامج"))
    } catch (e) { setImported(false); setError(friendlyError(e, t("فشل الاستيراد"))) }
    finally {
      setBusy('')
      requestAnimationFrame(() => document.getElementById('updates-import-btn')?.focus())
    }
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
        {info && !info.update_available && info.checked && (
          <p role="status">{isNewerVersion(info.current_version, info.latest_version)
            ? t("نسختك أحدث من أحدث إصدار منشور. لا يوجد تحديث جديد.")
            : t("أنت على أحدث إصدار. لا يوجد تحديث جديد.")}</p>
        )}
        {((info && !info.checked) || checkUnavailable) && (
          // The backend returns checked:false when the GitHub check
          // failed (offline / rate-limited / disabled). Never claim
          // "latest version" on a check that did not happen.
          <p role="status">{t("تعذر التحقق من التحديثات")}</p>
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
          <button className="btn btn-secondary" disabled={busy === 'check' || checkUnavailable} onClick={check}>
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
          <button id="updates-export-btn" className="btn btn-primary" disabled={busy === 'export' || checkUnavailable} onClick={doExport}>
            {t("تنزيل ملف النسخة الاحتياطية")}
          </button>
          <button id="updates-import-btn" className="btn btn-secondary" disabled={busy === 'import' || checkUnavailable}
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
                <button className="btn btn-secondary" disabled={busy === 'import' || checkUnavailable}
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
